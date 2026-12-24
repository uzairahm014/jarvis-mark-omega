"""Right-hand live system telemetry panel."""
from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QListWidget, QPushButton, QScrollArea,
                               QVBoxLayout, QWidget)

from ..widgets import HudFrame, MetricBar, Sparkline


class MonitorPanel(HudFrame):
    gaming_toggled = Signal(bool)

    def __init__(self, ctx, parent=None):
        super().__init__(parent)
        self.ctx = ctx
        self.setObjectName("Panel")
        self.setMinimumWidth(250)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 12, 12, 12)
        outer.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(6)
        title = QLabel("SYSTEM TELEMETRY")
        title.setObjectName("SectionLabel")
        header.addWidget(title)
        header.addStretch(1)
        self.gaming_btn = QPushButton("GAMING")
        self.gaming_btn.setObjectName("HeaderBtn")
        self.gaming_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.gaming_btn.setCheckable(True)
        self.gaming_btn.setChecked(bool(ctx.settings.get("monitoring.gaming_mode", False)))
        self.gaming_btn.setToolTip("Gaming mode: slower monitoring, no notifications, no overlays")
        self.gaming_btn.toggled.connect(self._on_gaming)
        header.addWidget(self.gaming_btn)
        outer.addLayout(header)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setStyleSheet("QScrollArea{background:transparent;border:none;}")
        content = QWidget()
        content.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(content)
        layout.setContentsMargins(0, 0, 4, 0)
        layout.setSpacing(9)

        def make_card(bar: MetricBar, spark: Sparkline) -> QFrame:
            card = HudFrame(bracket_size=10, bracket_alpha=150)
            card.setObjectName("MetricCard")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(10, 8, 10, 6)
            cl.setSpacing(5)
            cl.addWidget(bar)
            cl.addWidget(spark)
            return card

        self.cpu_bar = MetricBar("CPU", "#38d9ff")
        self.cpu_spark = Sparkline(color="#38d9ff")
        self.ram_bar = MetricBar("MEMORY", "#9feaff")
        self.ram_spark = Sparkline(color="#9feaff")
        self.gpu_bar = MetricBar("GPU", "#35e6a8")
        self.gpu_spark = Sparkline(color="#35e6a8")
        self.disk_bar = MetricBar("DISK", "#ffb454")
        layout.addWidget(make_card(self.cpu_bar, self.cpu_spark))
        layout.addWidget(make_card(self.ram_bar, self.ram_spark))
        layout.addWidget(make_card(self.gpu_bar, self.gpu_spark))
        disk_card = HudFrame(bracket_size=10, bracket_alpha=150)
        disk_card.setObjectName("MetricCard")
        dl = QVBoxLayout(disk_card)
        dl.setContentsMargins(10, 8, 10, 8)
        dl.addWidget(self.disk_bar)
        layout.addWidget(disk_card)

        self.detail = QLabel("Waiting for telemetry…")
        self.detail.setObjectName("Dim")
        self.detail.setStyleSheet("font-size: 11px; line-height: 1.5;")
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.detail)

        win_label = QLabel("ACTIVE WINDOW")
        win_label.setObjectName("SectionLabel")
        layout.addWidget(win_label)
        self.window_label = QLabel("—")
        self.window_label.setWordWrap(True)
        self.window_label.setStyleSheet("color:#bfeaff; font-size: 11px;")
        layout.addWidget(self.window_label)

        proc_label = QLabel("TOP PROCESSES")
        proc_label.setObjectName("SectionLabel")
        layout.addWidget(proc_label)
        self.proc_list = QListWidget()
        self.proc_list.setMaximumHeight(190)
        self.proc_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.proc_list.setStyleSheet("QListWidget::item{padding:3px 4px;font-size:11px;color:#a9c6da;}")
        layout.addWidget(self.proc_list)

        alert_label = QLabel("ALERTS")
        alert_label.setObjectName("SectionLabel")
        layout.addWidget(alert_label)
        self.alert_list = QListWidget()
        self.alert_list.setMaximumHeight(110)
        self.alert_list.setStyleSheet("QListWidget::item{padding:3px 4px;font-size:11px;color:#ffd58a;}")
        layout.addWidget(self.alert_list)

        layout.addStretch(1)
        scroll.setWidget(content)
        outer.addWidget(scroll, 1)

    def _on_gaming(self, checked: bool) -> None:
        self.ctx.settings.set("monitoring.gaming_mode", bool(checked))
        self.gaming_toggled.emit(bool(checked))

    def set_gaming(self, checked: bool) -> None:
        self.gaming_btn.blockSignals(True)
        self.gaming_btn.setChecked(checked)
        self.gaming_btn.blockSignals(False)

    def update_sample(self, sample: dict) -> None:
        if not sample:
            return
        cpu = sample.get("cpu")
        ram = sample.get("ram")
        gpu = sample.get("gpu") or {}
        disk = sample.get("disk") or {}
        self.cpu_bar.set(cpu)
        self.ram_bar.set(ram, f"{ram:.0f}% · {sample.get('ram_used_gb', '–')} GB" if ram is not None else None)
        if gpu.get("available"):
            self.gpu_bar.set(gpu.get("util"), f"{gpu.get('util', 0):.0f}% · {gpu.get('temp', '–')}°C" if gpu.get("util") is not None else "n/a")
        else:
            self.gpu_bar.set(None, "not detected")
        self.disk_bar.set(disk.get("percent"), f"{disk.get('percent', 0):.0f}% of {disk.get('total_gb', '–')} GB")
        history = self.ctx.monitor.history_copy()
        self.cpu_spark.set_values(history.get("cpu", []))
        self.ram_spark.set_values(history.get("ram", []))
        self.gpu_spark.set_values(history.get("gpu", []))

        lines = [
            f"Network  ↓ {sample.get('net_down_kbps', 0):.0f} KB/s   ↑ {sample.get('net_up_kbps', 0):.0f} KB/s",
            f"CPU {sample.get('cpu_count', '?')} threads · {sample.get('cpu_freq_mhz', 0):.0f} MHz"
            + (f" · {sample['cpu_temp']}°C" if sample.get("cpu_temp") is not None else ""),
        ]
        if gpu.get("available"):
            vram_used = gpu.get("mem_used_mb")
            vram_total = gpu.get("mem_total_mb")
            lines.append(f"{gpu.get('name', 'GPU')}" + (f" · VRAM {vram_used:.0f}/{vram_total:.0f} MB" if vram_used is not None and vram_total else ""))
        uptime = int(sample.get("uptime_s", 0))
        lines.append(f"Uptime {uptime // 3600}h {(uptime % 3600) // 60}m")
        battery = sample.get("battery")
        if battery:
            lines.append(f"Battery {battery['percent']}% ({'plugged in' if battery['plugged'] else 'on battery'})")
        self.detail.setText("\n".join(lines))

        window = sample.get("active_window") or {}
        self.window_label.setText(f"{window.get('title') or '—'}\n{window.get('process') or ''}".strip())

        self.proc_list.clear()
        for proc in sample.get("top_processes", [])[:8]:
            self.proc_list.addItem(f"{proc['name'][:20]:<20} {proc['memory_mb']:>6.0f} MB")

    def add_alert(self, alert: dict) -> None:
        stamp = time.strftime("%H:%M", time.localtime(alert.get("time", time.time())))
        prefix = "⚠ " if alert.get("level") != "info" else "• "
        self.alert_list.insertItem(0, f"{prefix}{stamp} {alert.get('text', '')}")
        while self.alert_list.count() > 25:
            self.alert_list.takeItem(self.alert_list.count() - 1)
