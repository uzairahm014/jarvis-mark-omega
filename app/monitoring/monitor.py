"""Real system monitoring: CPU, RAM, disk, network and NVIDIA GPU (via nvidia-smi)."""
from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from collections import deque
from typing import Any

import psutil

from ..core.events import MONITOR_SAMPLE, SYSTEM_ALERT, bus


def _nvidia_smi() -> str | None:
    if os.name != "nt":
        return shutil.which("nvidia-smi")
    candidates = [
        shutil.which("nvidia-smi"),
        r"C:\Windows\System32\nvidia-smi.exe",
        r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe",
    ]
    for candidate in candidates:
        if candidate and os.path.exists(candidate):
            return candidate
    return None


class SystemMonitor:
    def __init__(self, settings):
        self.settings = settings
        self._timer: threading.Thread | None = None
        self._stop = threading.Event()
        self._lock = threading.Lock()
        self.latest: dict[str, Any] = {}
        self.history: dict[str, deque] = {
            "cpu": deque(maxlen=120), "ram": deque(maxlen=120), "gpu": deque(maxlen=120), "net_down": deque(maxlen=120),
        }
        self.alerts: list[dict[str, Any]] = []
        self._alert_cooldown: dict[str, float] = {}
        self._smi = _nvidia_smi()
        self._gpu_name = ""
        self._last_net = psutil.net_io_counters()
        self._last_net_time = time.time()
        self._tick = 0
        self._cpu_warm = False

    # -- lifecycle ---------------------------------------------------
    def start(self) -> None:
        if self._timer and self._timer.is_alive():
            return
        self._stop.clear()
        self._timer = threading.Thread(target=self._loop, name="system-monitor", daemon=True)
        self._timer.start()

    def stop(self) -> None:
        self._stop.set()
        if self._timer:
            self._timer.join(timeout=2)

    def _interval(self) -> float:
        if self.settings.get("monitoring.gaming_mode", False):
            return float(self.settings.get("monitoring.gaming_interval", 5.0))
        return float(self.settings.get("monitoring.interval", 1.5))

    def _loop(self) -> None:
        psutil.cpu_percent(interval=None)
        while not self._stop.is_set():
            try:
                sample = self.sample()
                with self._lock:
                    self.latest = sample
                bus.emit(MONITOR_SAMPLE, sample)
            except Exception as exc:
                bus.emit("activity", f"Monitor error: {exc}")
            self._stop.wait(self._interval())

    # -- sampling ----------------------------------------------------
    def _gpu(self) -> dict[str, Any]:
        if not self._smi:
            return {"available": False, "name": "", "util": None, "temp": None, "mem_used_mb": None, "mem_total_mb": None}
        try:
            result = subprocess.run(
                [self._smi, "--query-gpu=name,utilization.gpu,temperature.gpu,memory.used,memory.total",
                 "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5,
            )
            if result.returncode != 0 or not result.stdout.strip():
                return {"available": False, "name": "", "util": None, "temp": None, "mem_used_mb": None, "mem_total_mb": None}
            line = result.stdout.strip().splitlines()[0]
            parts = [p.strip() for p in line.split(",")]
            name, util, temp, mem_used, mem_total = (parts + ["", "", "", "", ""])[:5]
            self._gpu_name = name
            return {
                "available": True, "name": name,
                "util": float(util) if util.replace(".", "", 1).isdigit() else None,
                "temp": float(temp) if temp.replace(".", "", 1).isdigit() else None,
                "mem_used_mb": float(mem_used) if mem_used.replace(".", "", 1).isdigit() else None,
                "mem_total_mb": float(mem_total) if mem_total.replace(".", "", 1).isdigit() else None,
            }
        except Exception:
            return {"available": False, "name": "", "util": None, "temp": None, "mem_used_mb": None, "mem_total_mb": None}

    def sample(self) -> dict[str, Any]:
        cpu_total = psutil.cpu_percent(interval=None)
        cpu_per_core = psutil.cpu_percent(interval=None, percpu=True)
        memory = psutil.virtual_memory()
        swap = psutil.swap_memory()
        try:
            disk = psutil.disk_usage(os.path.splitdrive(os.path.expanduser("~"))[0] + os.sep)
            disk_info = {"percent": disk.percent, "used_gb": round(disk.used / 1e9, 1), "total_gb": round(disk.total / 1e9, 1)}
        except Exception:
            disk_info = {"percent": 0.0, "used_gb": 0.0, "total_gb": 0.0}
        net = psutil.net_io_counters()
        now = time.time()
        elapsed = max(0.001, now - self._last_net_time)
        down_rate = (net.bytes_recv - self._last_net.bytes_recv) / elapsed / 1024
        up_rate = (net.bytes_sent - self._last_net.bytes_sent) / elapsed / 1024
        self._last_net = net
        self._last_net_time = now
        gpu = self._gpu()
        temps: dict[str, float] = {}
        try:
            raw = psutil.sensors_temperatures()  # type: ignore[attr-defined]
            for key, entries in (raw or {}).items():
                if entries:
                    temps[key] = round(entries[0].current, 1)
        except Exception:
            pass
        try:
            battery = psutil.sensors_battery()
            battery_info = None if battery is None else {"percent": round(battery.percent, 1), "plugged": battery.power_plugged}
        except Exception:
            battery_info = None

        active_apps = []
        try:
            from ..computer.applications import active_window
            active_apps.append(active_window())
        except Exception:
            pass
        top_procs = []
        for proc in sorted(psutil.process_iter(["pid", "name", "memory_info", "cpu_percent"]), key=lambda p: (p.info.get("memory_info").rss if p.info.get("memory_info") else 0), reverse=True)[:8]:
            try:
                top_procs.append({
                    "pid": proc.info["pid"], "name": proc.info.get("name") or "?",
                    "memory_mb": round((proc.info.get("memory_info").rss if proc.info.get("memory_info") else 0) / 1048576, 1),
                    "cpu": proc.info.get("cpu_percent") or 0.0,
                })
            except Exception:
                continue

        sample = {
            "time": now,
            "cpu": round(cpu_total, 1),
            "cpu_per_core": [round(v, 1) for v in cpu_per_core],
            "cpu_count": psutil.cpu_count(logical=True) or 0,
            "cpu_freq_mhz": round((psutil.cpu_freq().current if psutil.cpu_freq() else 0) or 0),
            "cpu_temp": temps.get("coretemp", temps.get("cpu_thermal", None)) or temps.get("acpitz"),
            "ram": round(memory.percent, 1),
            "ram_used_gb": round(memory.used / 1e9, 1),
            "ram_total_gb": round(memory.total / 1e9, 1),
            "swap": round(swap.percent, 1),
            "disk": disk_info,
            "net_down_kbps": round(down_rate, 1),
            "net_up_kbps": round(up_rate, 1),
            "gpu": gpu,
            "active_window": active_apps[0] if active_apps else {},
            "top_processes": top_procs,
            "battery": battery_info,
            "uptime_s": int(now - psutil.boot_time()),
            "gaming_mode": bool(self.settings.get("monitoring.gaming_mode", False)),
        }
        with self._lock:
            self.latest = sample
            self.history["cpu"].append(sample["cpu"])
            self.history["ram"].append(sample["ram"])
            self.history["gpu"].append(gpu["util"] if gpu["available"] and gpu["util"] is not None else 0.0)
            self.history["net_down"].append(sample["net_down_kbps"])
        self._check_alerts(sample)
        return sample

    def _check_alerts(self, sample: dict[str, Any]) -> None:
        limits = self.settings.get("monitoring.alerts", {}) or {}
        now = time.time()
        checks = [
            ("cpu", sample["cpu"], float(limits.get("cpu", 92)), f"CPU usage is {sample['cpu']}%"),
            ("ram", sample["ram"], float(limits.get("ram", 92)), f"RAM usage is {sample['ram']}%"),
        ]
        gpu = sample["gpu"]
        if gpu.get("available") and gpu.get("temp") is not None:
            checks.append(("gpu_temp", gpu["temp"], float(limits.get("gpu_temp", 84)), f"GPU temperature is {gpu['temp']}°C"))
        for key, value, limit, text in checks:
            if value >= limit and now - self._alert_cooldown.get(key, 0) > 300:
                self._alert_cooldown[key] = now
                alert = {"key": key, "text": text, "time": now, "level": "critical" if value >= limit + 5 else "warning"}
                with self._lock:
                    self.alerts.append(alert)
                    self.alerts = self.alerts[-30:]
                bus.emit(SYSTEM_ALERT, alert)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.latest)

    def history_copy(self) -> dict[str, list[float]]:
        with self._lock:
            return {key: list(values) for key, values in self.history.items()}
