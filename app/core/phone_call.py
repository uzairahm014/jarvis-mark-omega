"""Call the user's phone when JARVIS finishes a task (Twilio Programmable Voice).

This is optional and off by default. To turn it on:

1. Make a Twilio account, buy or use a Twilio phone number, and copy the Account SID,
   the Auth Token and the Twilio number.
2. In ``config.json`` (data folder) set::

       "alerts": {"call_enabled": true, "twilio_sid": "AC...", "twilio_from": "+1...",
                  "call_to": "+44..."}

3. Put the Auth Token in ``secrets.json`` as ``{"twilio": "..."}``.

The same values are read from the environment variables ``TWILIO_ACCOUNT_SID``,
``TWILIO_AUTH_TOKEN``, ``TWILIO_FROM_NUMBER`` and ``JARVIS_CALL_TO``.
"""
from __future__ import annotations

import os
import threading
from typing import Any
from xml.sax.saxutils import escape

import httpx

from .events import bus

CALLS_URL = "https://api.twilio.com/2010-04-01/Accounts/{sid}/Calls.json"


def _clean(number: str) -> str:
    return "".join(ch for ch in str(number or "").strip() if ch.isdigit() or ch == "+")[:20]


def call_config(settings) -> dict[str, str]:
    def pick(key: str, env: str) -> str:
        value = ""
        if settings is not None:
            try:
                value = str(settings.get(f"alerts.{key}", "") or "").strip()
            except Exception:
                value = ""
        return value or os.environ.get(env, "").strip()

    token = ""
    if settings is not None:
        try:
            token = str(settings.get_api_key("twilio") or "").strip()
        except Exception:
            token = ""
    token = token or os.environ.get("TWILIO_AUTH_TOKEN", "").strip()
    return {"sid": pick("twilio_sid", "TWILIO_ACCOUNT_SID"), "token": token,
            "from": pick("twilio_from", "TWILIO_FROM_NUMBER"), "to": pick("call_to", "JARVIS_CALL_TO")}


def is_ready(settings) -> bool:
    return all(call_config(settings).values())


def twiml(message: str) -> str:
    text = escape(" ".join(str(message or "Task complete.").split())[:500])
    return f'<Response><Say voice="alice">{text}</Say><Pause length="1"/><Say voice="alice">{text}</Say></Response>'


def place_call(settings, message: str, permissions=None) -> dict[str, Any]:
    if permissions is not None:
        permissions.check("alerts.call", "Call your phone", str(message)[:80])
    cfg = call_config(settings)
    labels = (("Twilio Account SID", "sid"), ("Twilio Auth Token", "token"), ("Twilio From number", "from"), ("your phone number", "to"))
    missing = [label for label, key in labels if not cfg[key]]
    if missing:
        return {"ok": False, "message": "Phone calls are not set up yet. Missing: " + ", ".join(missing) + "."}
    to, sender = _clean(cfg["to"]), _clean(cfg["from"])
    if not to.startswith("+") or not sender.startswith("+"):
        return {"ok": False, "message": "Phone numbers must start with + and the country code, for example +447700900123."}
    try:
        res = httpx.post(CALLS_URL.format(sid=cfg["sid"]), auth=(cfg["sid"], cfg["token"]),
                         data={"To": to, "From": sender, "Twiml": twiml(message)}, timeout=20.0)
    except Exception as exc:
        return {"ok": False, "message": f"Could not reach Twilio: {exc}"}
    if res.status_code not in (200, 201):
        detail = ""
        try:
            detail = str(res.json().get("message", ""))[:200]
        except Exception:
            detail = res.text[:200]
        return {"ok": False, "message": f"Twilio refused the call (HTTP {res.status_code}): {detail}"}
    sid = ""
    try:
        sid = str(res.json().get("sid", ""))
    except Exception:
        pass
    return {"ok": True, "message": f"Calling {to} now: {message}", "call_sid": sid}


def task_done_text(title: str, status: str) -> str:
    title = " ".join(str(title or "your task").split())[:120]
    if status == "completed":
        return f"JARVIS here, sir. The task {title} is complete."
    if status == "failed":
        return f"JARVIS here, sir. The task {title} has failed. Please check the task list."
    return f"JARVIS here, sir. The task {title} was cancelled."


def task_done_call(settings, title: str, status: str) -> bool:
    """Call the user's phone when a task ends, if call alerts are on and set up. Non-blocking."""
    if settings is None or status not in ("completed", "failed", "cancelled"):
        return False
    try:
        if not bool(settings.get("alerts.call_enabled", False)) or not is_ready(settings):
            return False
    except Exception:
        return False
    message = task_done_text(title, status)

    def worker() -> None:
        result = place_call(settings, message)
        try:
            bus.emit("alerts.call", {"task": title, "status": status, "ok": result.get("ok"), "message": result.get("message")})
        except Exception:
            pass

    threading.Thread(target=worker, name="jarvis-call", daemon=True).start()
    return True
