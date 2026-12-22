"""Plugin manager: discovery, permission-checked installation and isolated execution."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from ..core.permissions import ALL_PERMISSIONS, PermissionDenied

REQUIRED_FIELDS = ("name", "version", "description", "entry")


class PluginManager:
    def __init__(self, settings, db, permissions, examples_dir: Path | None = None):
        self.settings = settings
        self.db = db
        self.permissions = permissions
        self.plugins_dir = Path(settings.home) / "plugins"
        self.plugins_dir.mkdir(parents=True, exist_ok=True)
        self.examples_dir = examples_dir or (Path(__file__).resolve().parents[2] / "plugins_examples")
        self.worker = Path(__file__).with_name("worker.py")
        self._sync_examples()

    def _sync_examples(self) -> None:
        if not self.examples_dir.exists():
            return
        for folder in self.examples_dir.iterdir():
            if not (folder / "manifest.json").exists():
                continue
            target = self.plugins_dir / folder.name
            if not target.exists():
                shutil.copytree(folder, target)

    # -- discovery ---------------------------------------------------
    def _manifest(self, folder: Path) -> dict[str, Any] | None:
        try:
            data = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
            if all(field in data for field in REQUIRED_FIELDS):
                data["folder"] = str(folder)
                data.setdefault("permissions", [])
                data.setdefault("config", {})
                return data
        except Exception:
            pass
        return None

    def _db_state(self, name: str) -> dict[str, Any]:
        row = self.db.query_one("SELECT * FROM plugins WHERE name=?", (name,))
        return row or {}

    def list(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for folder in sorted(self.plugins_dir.iterdir()):
            if not folder.is_dir():
                continue
            manifest = self._manifest(folder)
            if not manifest:
                continue
            state = self._db_state(manifest["name"])
            manifest["enabled"] = bool(state.get("enabled", 1)) if state else True
            manifest["installed_at"] = state.get("installed_at", 0)
            manifest["permissions_ok"] = all(p in ALL_PERMISSIONS for p in manifest["permissions"])
            out.append(manifest)
        return out

    def get(self, name: str) -> dict[str, Any] | None:
        for plugin in self.list():
            if plugin["name"] == name or Path(plugin["folder"]).name == name:
                return plugin
        return None

    def install(self, source_folder: str) -> dict[str, Any]:
        src = Path(source_folder).expanduser().resolve()
        manifest = self._manifest(src)
        if not manifest:
            return {"ok": False, "message": "Invalid plugin: manifest.json must contain name, version, description and entry."}
        unknown = [p for p in manifest["permissions"] if p not in ALL_PERMISSIONS]
        if unknown:
            return {"ok": False, "message": f"Plugin requests unknown permissions: {', '.join(unknown)}"}
        try:
            self.permissions.check("plugin.install", f"Install plugin '{manifest['name']}'", f"Permissions requested: {', '.join(manifest['permissions']) or 'none'}")
        except PermissionDenied as exc:
            return {"ok": False, "message": str(exc)}
        target = self.plugins_dir / manifest["name"].lower().replace(" ", "_")
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(src, target)
        self.db.execute(
            "INSERT INTO plugins(name, version, enabled, installed_at) VALUES(?,?,1,?) ON CONFLICT(name) DO UPDATE SET version=excluded.version, enabled=1, installed_at=excluded.installed_at",
            (manifest["name"], manifest["version"], time.time()),
        )
        return {"ok": True, "message": f"Installed plugin '{manifest['name']}' v{manifest['version']}."}

    def uninstall(self, name: str) -> dict[str, Any]:
        plugin = self.get(name)
        if not plugin:
            return {"ok": False, "message": f"No plugin named '{name}'."}
        shutil.rmtree(plugin["folder"], ignore_errors=True)
        self.db.execute("DELETE FROM plugins WHERE name=?", (plugin["name"],))
        return {"ok": True, "message": f"Removed plugin '{plugin['name']}'."}

    def set_enabled(self, name: str, enabled: bool) -> dict[str, Any]:
        plugin = self.get(name)
        if not plugin:
            return {"ok": False, "message": f"No plugin named '{name}'."}
        self.db.execute(
            "INSERT INTO plugins(name, version, enabled, installed_at) VALUES(?,?,?,?) ON CONFLICT(name) DO UPDATE SET enabled=excluded.enabled",
            (plugin["name"], plugin["version"], 1 if enabled else 0, time.time()),
        )
        return {"ok": True, "message": f"Plugin '{plugin['name']}' {'enabled' if enabled else 'disabled'}."}

    def update_config(self, name: str, config: dict[str, Any]) -> dict[str, Any]:
        plugin = self.get(name)
        if not plugin:
            return {"ok": False, "message": f"No plugin named '{name}'."}
        self.db.execute(
            "INSERT INTO plugins(name, version, enabled, config, installed_at) VALUES(?,?,1,?,?) ON CONFLICT(name) DO UPDATE SET config=excluded.config",
            (plugin["name"], plugin["version"], json.dumps(config), time.time()),
        )
        return {"ok": True, "message": "Plugin configuration saved."}

    def log(self, plugin: str, level: str, message: str) -> None:
        self.db.execute("INSERT INTO plugin_logs(plugin, level, message, created_at) VALUES(?,?,?,?)",
                        (plugin, level, message[:2000], time.time()))

    def logs(self, plugin: str | None = None, limit: int = 100) -> list[dict[str, Any]]:
        if plugin:
            return self.db.query("SELECT * FROM plugin_logs WHERE plugin=? ORDER BY id DESC LIMIT ?", (plugin, limit))
        return self.db.query("SELECT * FROM plugin_logs ORDER BY id DESC LIMIT ?", (limit,))

    def run(self, name: str, args: dict[str, Any] | None = None) -> dict[str, Any]:
        plugin = self.get(name)
        if not plugin:
            return {"ok": False, "message": f"No plugin named '{name}'. Available: {', '.join(p['name'] for p in self.list()) or 'none'}"}
        if not plugin["enabled"]:
            return {"ok": False, "message": f"Plugin '{plugin['name']}' is disabled."}
        # Declared permissions are enforced before launch: a plugin whose permissions are denied cannot run.
        for permission in plugin["permissions"]:
            rule = self.permissions.rule(permission)
            if rule == "deny":
                msg = f"Plugin '{plugin['name']}' needs permission '{permission}', which is denied."
                self.log(plugin["name"], "error", msg)
                return {"ok": False, "message": msg}
        payload = json.dumps(args or {})
        if getattr(sys, "frozen", False):
            # Packaged exe: the app itself acts as the worker process (no separate Python interpreter).
            command = [sys.executable, "--plugin-worker", plugin["folder"], payload]
        else:
            command = [sys.executable, "-I", str(self.worker), plugin["folder"], payload]
        try:
            result = subprocess.run(
                command,
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60, cwd=plugin["folder"],
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except subprocess.TimeoutExpired:
            self.log(plugin["name"], "error", "Plugin timed out after 60s.")
            return {"ok": False, "message": f"Plugin '{plugin['name']}' timed out after 60 seconds."}
        except Exception as exc:
            return {"ok": False, "message": f"Could not start plugin: {exc}"}
        line = (result.stdout or "").strip().splitlines()[-1] if (result.stdout or "").strip() else ""
        try:
            data = json.loads(line)
        except Exception:
            data = {"ok": False, "output": "", "error": (result.stderr or result.stdout or "no output").strip()[:500]}
        if data.get("ok"):
            output = str(data.get("output", ""))
            self.log(plugin["name"], "info", output[:500] or "ran successfully")
            return {"ok": True, "message": output or f"Plugin '{plugin['name']}' ran successfully.", "output": output}
        error = str(data.get("error", "unknown error"))
        self.log(plugin["name"], "error", error[:500])
        return {"ok": False, "message": f"Plugin '{plugin['name']}' failed: {error[:500]}"}
