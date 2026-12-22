"""Example JARVIS plugin: system_report. Reads real metrics with psutil."""

import platform
import time


def run(args, context):
    try:
        import psutil
    except Exception as exc:
        return f"psutil is not available in the plugin environment: {exc}"
    cpu = psutil.cpu_percent(interval=0.3)
    mem = psutil.virtual_memory()
    net = psutil.net_io_counters()
    uptime = int(time.time() - psutil.boot_time())
    lines = [
        f"System report for {platform.node()} ({platform.system()} {platform.release()})",
        f"CPU usage: {cpu:.1f}% across {psutil.cpu_count(logical=True)} logical cores",
        f"Memory: {mem.percent:.0f}% used ({mem.used / 1e9:.1f} GB of {mem.total / 1e9:.1f} GB)",
        f"Network totals: {net.bytes_sent / 1e9:.2f} GB sent, {net.bytes_recv / 1e9:.2f} GB received",
        f"Uptime: {uptime // 3600}h {(uptime % 3600) // 60}m",
    ]
    return "\n".join(lines)
