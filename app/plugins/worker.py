"""Isolated plugin worker. Runs one plugin call in a separate Python process.

Usage: python -I worker.py <plugin_dir> <args_json>
       JARVIS-MARK-OMEGA.exe --plugin-worker <plugin_dir> <args_json>   (frozen build)
Prints one JSON object: {"ok": bool, "output": str, "error": str}
"""
from __future__ import annotations

import importlib.util
import json
import sys
import traceback
from pathlib import Path


def _emit(payload: dict) -> None:
    """Write one JSON line to stdout. Works in windowed frozen builds where sys.stdout can be None."""
    text = json.dumps(payload)
    stream = sys.stdout
    if stream is None:
        try:
            import os

            stream = os.fdopen(os.dup(1), "w", encoding="utf-8")
        except Exception:
            return
    try:
        stream.write(text + "\n")
        stream.flush()
    except Exception:
        pass


def main() -> int:
    argv = [arg for arg in sys.argv[1:] if arg != "--plugin-worker"]
    if len(argv) < 2:
        _emit({"ok": False, "output": "", "error": "usage: worker.py <plugin_dir> <args_json>"})
        return 2
    plugin_dir = Path(argv[0]).resolve()
    try:
        args = json.loads(argv[1]) if argv[1] else {}
    except Exception:
        args = {}
    try:
        manifest = json.loads((plugin_dir / "manifest.json").read_text(encoding="utf-8"))
        entry = manifest.get("entry", "plugin.py")
        entry_path = (plugin_dir / entry).resolve()
        if plugin_dir not in entry_path.parents and entry_path.parent != plugin_dir:
            raise ValueError("Plugin entry must be inside the plugin folder.")
        spec = importlib.util.spec_from_file_location("jarvis_plugin", entry_path)
        module = importlib.util.module_from_spec(spec)
        sys.path.insert(0, str(plugin_dir))
        sys.modules["jarvis_plugin"] = module
        spec.loader.exec_module(module)
        if not hasattr(module, "run"):
            raise ValueError("Plugin has no run(args, context) function.")
        context = {"config": manifest.get("config", {}), "home": str(Path.home()), "plugin_dir": str(plugin_dir)}
        output = module.run(args, context)
        _emit({"ok": True, "output": "" if output is None else str(output), "error": ""})
        return 0
    except Exception as exc:
        _emit({"ok": False, "output": "", "error": f"{exc}\n{traceback.format_exc(limit=3)}"})
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
