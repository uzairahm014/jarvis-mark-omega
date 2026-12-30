"""Granular permission manager with confirmation prompts and audit log.

Rules per permission: "allow", "ask" or "deny". When a rule is "ask",
a confirmation callback is called. If no callback answers in time the
request is denied (fail closed).
"""
from __future__ import annotations

import threading
import uuid
from typing import Any, Callable

ALL_PERMISSIONS: dict[str, str] = {
    "app.launch": "Launch applications",
    "app.close": "Close applications",
    "files.read": "Read files",
    "files.write": "Create, move, copy or rename files",
    "files.delete": "Delete files and folders",
    "terminal.execute": "Run terminal commands",
    "terminal.admin": "Run administrator commands",
    "mouse_keyboard": "Control mouse and keyboard",
    "browser.open": "Open websites and search the web",
    "browser.download": "Download files",
    "screen.capture": "Capture the screen",
    "webcam": "Use the webcam",
    "microphone": "Use the microphone",
    "system.volume": "Change volume",
    "system.media": "Control media playback",
    "system.startup": "Change startup applications",
    "system.notification": "Show notifications",
    "process.kill": "Close running processes",
    "install.software": "Install software",
    "message.send": "Send messages",
    "purchase": "Make purchases",
    "security.change": "Change security settings",
    "security.key": "Save an AI key",
    "ui.commit": "Press buttons that pay, send, delete or accept",
    "system.power": "Shut down, restart or sleep the computer",
    "app.update": "Update JARVIS",
    "security.link": "Let your phone connect to this computer",
    "remote.files": "Remote file access",
    "plugin.install": "Install plugins",
    "trading.read": "Read MetaTrader 5 account, prices and positions",
    "trading.trade": "Place and close MetaTrader 5 orders",
    "trading.auto": "Run the autonomous MetaTrader 5 trader",
    "gestures.control": "Control the mouse with hand gestures",
    "alerts.call": "Call your phone",
}

# Deny-list: never allowed to be auto-approved by the assistant loop.
ALWAYS_ASK = {"files.delete", "terminal.execute", "terminal.admin", "process.kill",
              "install.software", "message.send", "purchase", "security.change", "security.link", "security.key", "ui.commit", "system.power", "app.update",
              "browser.download", "system.startup", "remote.files", "plugin.install",
              "trading.trade", "trading.auto", "gestures.control", "alerts.call"}


class PermissionDenied(Exception):
    pass


class PermissionManager:
    def __init__(self, settings, db, confirm_callback: Callable[[dict], bool] | None = None):
        self.settings = settings
        self.db = db
        self.confirm_callback = confirm_callback
        self._lock = threading.Lock()
        self._pending: dict[str, dict[str, Any]] = {}

    def set_confirm_callback(self, callback: Callable[[dict], bool] | None) -> None:
        self.confirm_callback = callback

    def _rules(self) -> dict[str, str]:
        rules = self.settings.get("permissions.rules", {})
        return dict(rules) if isinstance(rules, dict) else {}

    def rule(self, permission: str) -> str:
        return self._rules().get(permission, "ask")

    def set_rule(self, permission: str, mode: str) -> None:
        if mode not in ("allow", "ask", "deny"):
            raise ValueError("mode must be allow, ask or deny")
        rules = self._rules()
        rules[permission] = mode
        self.settings.set("permissions.rules", rules)

    def check(self, permission: str, action: str, detail: str = "", *, auto_ask: bool = True) -> bool:
        """Return True when the action may proceed. Raises PermissionDenied otherwise."""
        rule = self.rule(permission)
        if permission in ALWAYS_ASK and rule == "allow" and not auto_ask:
            rule = "ask"
        if rule == "deny":
            self.db.log_audit(permission, action, "deny", detail)
            raise PermissionDenied(f"Permission '{permission}' is disabled in Settings > Security ({action}).")
        if rule == "allow":
            self.db.log_audit(permission, action, "allow", detail)
            return True
        # ask
        if self.confirm_callback is None:
            self.db.log_audit(permission, action, "deny-no-ui", detail)
            raise PermissionDenied(f"Confirmation required for '{permission}' ({action}) but no confirmation channel is available.")
        request_id = uuid.uuid4().hex[:10]
        request = {
            "id": request_id,
            "permission": permission,
            "title": ALL_PERMISSIONS.get(permission, permission),
            "action": action,
            "detail": detail,
        }
        self._pending[request_id] = request
        try:
            approved = self._ask_everywhere(request)
        except Exception:
            approved = False
        finally:
            self._pending.pop(request_id, None)
        self.db.log_audit(permission, action, "allow-user" if approved else "deny-user", detail)
        if not approved:
            raise PermissionDenied(f"User did not approve: {action}")
        return True

    # -- approvals: answered on this computer or on the linked phone, whichever comes first ----------
    def _ask_everywhere(self, request: dict[str, Any]) -> bool:
        done, box = threading.Event(), {"ok": False}

        def settle(ok: bool) -> None:
            if not done.is_set():
                box["ok"] = bool(ok)
                done.set()

        def local() -> None:
            try:
                settle(bool(self.confirm_callback(request)))
            except Exception:
                settle(False)

        request["settle"] = settle
        request["done"] = done
        threading.Thread(target=local, daemon=True, name="confirm").start()
        done.wait(185)
        return box["ok"]

    def pending(self) -> dict[str, str] | None:
        """The oldest open question, in words that can be spoken on the phone."""
        for request in list(self._pending.values()):
            detail = str(request["detail"]).strip()
            return {"id": request["id"], "text": request["action"] + (f": {detail[:160]}" if detail else "")}
        return None

    def answer(self, request_id: str, ok: bool) -> bool:
        request = self._pending.get(request_id)
        if not request or "settle" not in request or request["done"].is_set():
            return False
        request["settle"](ok is True)
        return True

    def audit(self, limit: int = 200) -> list[dict]:
        return self.db.query("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,))
