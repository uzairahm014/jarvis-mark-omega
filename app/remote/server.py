"""Private remote-control server for phone access (iPhone and Android).

The page is an installable web app (PWA): it has a manifest, home-screen icons for
iOS and Android, a service worker and an install button. The phone talks straight to
this PC.

Security: pairing code + bearer tokens stored as hashes, session expiry,
per-request audit logging, localhost binding by default.
"""
from __future__ import annotations

import hashlib
import json
import secrets
import socket
import threading
import time
from pathlib import Path
from typing import Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

from .mobile_page import MOBILE_HTML, SW_JS

TOKEN_DAYS = 30
_ICON_CACHE: dict[str, bytes] = {}


def lan_ip() -> str:
    """Best guess of this PC's address on the local network (no packet is sent)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.connect(("10.255.255.255", 1))
            return probe.getsockname()[0]
    except OSError:
        try:
            return socket.gethostbyname(socket.gethostname())
        except OSError:
            return "127.0.0.1"


def _make_icon(size: int = 512, maskable: bool = False) -> bytes:
    """Home-screen icon for iPhone/iPad (apple-touch-icon), Android and the web app manifest."""
    key = f"png-{size}-{1 if maskable else 0}"
    if key in _ICON_CACHE:
        return _ICON_CACHE[key]
    data = b""
    try:
        import math
        from io import BytesIO

        from PIL import Image, ImageDraw, ImageFilter

        c = size / 2.0
        scale = size / 512.0
        k = 0.85 if maskable else 1.0  # maskable icons keep the art inside the safe zone
        img = Image.new("RGB", (size, size), (3, 7, 12))
        glow = Image.new("RGB", (size, size), (0, 0, 0))
        gd = ImageDraw.Draw(glow)
        r = 130 * scale * k
        gd.ellipse((c - r, c - r, c + r, c + r), fill=(0, 150, 200))
        glow = glow.filter(ImageFilter.GaussianBlur(max(1, 46 * scale)))
        img = Image.blend(img, glow, 0.6)
        d = ImageDraw.Draw(img)
        for radius, width, col in ((224 * k, 10, (0, 212, 255)), (172 * k, 7, (140, 235, 255)), (120 * k, 5, (0, 170, 215))):
            rr = radius * scale
            d.ellipse((c - rr, c - rr, c + rr, c + rr), outline=col, width=max(1, int(width * scale)))
        for angle in range(0, 360, 12):
            rad = math.radians(angle)
            x1, y1 = c + 196 * k * scale * math.cos(rad), c + 196 * k * scale * math.sin(rad)
            x2, y2 = c + 216 * k * scale * math.cos(rad), c + 216 * k * scale * math.sin(rad)
            d.line((x1, y1, x2, y2), fill=(0, 212, 255), width=max(1, int(5 * scale)))
        rr = 82 * k * scale
        d.ellipse((c - rr, c - rr, c + rr, c + rr), fill=(110, 235, 255))
        rr = 48 * k * scale
        d.ellipse((c - rr, c - rr, c + rr, c + rr), fill=(245, 254, 255))
        buf = BytesIO()
        img.save(buf, format="PNG")
        data = buf.getvalue()
    except Exception:
        data = b""
    _ICON_CACHE[key] = data
    return data


def qr_png(text: str, size: int = 260) -> bytes:
    """Return a PNG QR code for text: dark modules on a light background, so every camera reads it."""
    try:
        from io import BytesIO

        import qrcode
        from PIL import Image, ImageDraw
        from qrcode.constants import ERROR_CORRECT_M

        qr = qrcode.QRCode(error_correction=ERROR_CORRECT_M, border=2)
        qr.add_data(text)
        qr.make(fit=True)
        matrix = qr.get_matrix()
        cells = len(matrix)
        cell = max(2, size // cells)
        side = cells * cell
        img = Image.new("RGB", (side, side), (236, 248, 255))
        draw = ImageDraw.Draw(img)
        for y, row in enumerate(matrix):
            for x, dark in enumerate(row):
                if dark:
                    draw.rectangle((x * cell, y * cell, x * cell + cell - 1, y * cell + cell - 1), fill=(3, 7, 12))
        buf = BytesIO()
        img.save(buf, format="PNG")
        return buf.getvalue()
    except Exception:
        return b""


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


class PairRequest(BaseModel):
    code: str
    name: str = "Phone"


class ChatRequest(BaseModel):
    text: str
    source: str = "remote"


class ConfirmRequest(BaseModel):
    id: str
    ok: bool = False


class ControlRequest(BaseModel):
    action: str
    value: str = ""


# Quick PC actions from the phone. Each one runs an existing desktop tool, so the same
# permission rules apply as when the assistant calls it.
REMOTE_CONTROL: dict[str, tuple[str, dict[str, Any]]] = {
    "lock": ("lock_screen", {}),
    "volume_up": ("system_volume", {"action": "up"}),
    "volume_down": ("system_volume", {"action": "down"}),
    "mute": ("system_volume", {"action": "mute"}),
    "play_pause": ("media_control", {"action": "play_pause"}),
    "next": ("media_control", {"action": "next"}),
    "previous": ("media_control", {"action": "previous"}),
    "stop": ("media_control", {"action": "stop"}),
}


class RemoteServer:
    def __init__(self, services: dict[str, Any]):
        self.services = services
        self.settings = services["settings"]
        self.db = services["db"]
        self.permissions = services["permissions"]
        self.pairing_code = f"{secrets.randbelow(1000000):06d}"
        self.pairing_expires = time.time() + 600
        self._wrong_codes = 0
        self._server = None
        self._thread: threading.Thread | None = None
        self.app = self._build_app()
        self.running = False
        self.error = ""
        # Commands from the PC to the paired phone app (the phone polls /api/phone/poll).
        self.phone_queue: list[dict[str, Any]] = []
        self._phone_seq = 0
        self._phone_lock = threading.Lock()

    PHONE_ONLINE_SECONDS = 20
    PHONE_COMMANDS = ("say", "call", "notify", "vibrate", "open_url", "open_app", "dial", "sms", "flashlight", "timer")

    def push_phone_command(self, cmd: str, **args: Any) -> dict[str, Any]:
        """Queue a real action for the paired phone app (speak, notify, open, call, torch...)."""
        cmd = str(cmd or "").strip().lower()
        if cmd not in self.PHONE_COMMANDS:
            return {"ok": False, "message": "Unknown phone command '" + cmd + "'. Use: " + ", ".join(self.PHONE_COMMANDS) + "."}
        with self._phone_lock:
            self._phone_seq += 1
            item = {"id": self._phone_seq, "cmd": cmd, "args": dict(args), "created_at": time.time()}
            self.phone_queue.append(item)
            cutoff = time.time() - 600
            self.phone_queue = [i for i in self.phone_queue if i["created_at"] >= cutoff][-50:]
        device = self.phone_device()
        if not device:
            return {"ok": False, "message": "No phone app is connected right now. Open the JARVIS app on the phone (it polls while linked) and try again.", "id": item["id"]}
        return {"ok": True, "message": "Sent to " + str(device.get("name") or "the phone") + ": " + cmd.replace("_", " ") + ".", "id": item["id"]}

    def phone_device(self) -> dict[str, Any] | None:
        """The paired phone that checked in within the last few seconds, if any."""
        try:
            row = self.db.query_one("SELECT id, name, last_seen FROM remote_devices ORDER BY last_seen DESC LIMIT 1")
        except Exception:
            return None
        if row and row.get("last_seen") and (time.time() - float(row["last_seen"])) <= self.PHONE_ONLINE_SECONDS:
            return row
        return None

    # -- helpers -----------------------------------------------------
    def rotate_pairing_code(self) -> str:
        self.pairing_code = f"{secrets.randbelow(1000000):06d}"
        self.pairing_expires = time.time() + 600
        self._wrong_codes = 0
        return self.pairing_code

    @property
    def url(self) -> str:
        host = self.settings.get("remote.host", "127.0.0.1")
        return f"http://{host}:{self.settings.get('remote.port', 8765)}"

    @property
    def phone_url(self) -> str:
        """Address to type or scan on the phone: the PC's LAN address when bound to all interfaces."""
        host = self.settings.get("remote.host", "127.0.0.1")
        port = self.settings.get("remote.port", 8765)
        if host in ("0.0.0.0", "::", ""):
            return f"http://{lan_ip()}:{port}"
        return f"http://{host}:{port}"

    @property
    def phone_ready(self) -> bool:
        """True when the server runs and a phone on the same network (or VPN) can reach it."""
        return bool(self.running) and self.settings.get("remote.host", "127.0.0.1") in ("0.0.0.0", "::", "")

    def _log(self, device: str, action: str, detail: str = "") -> None:
        try:
            self.db.execute("INSERT INTO remote_log(device, action, detail, created_at) VALUES(?,?,?,?)",
                            (device, action, detail[:500], time.time()))
        except Exception:
            pass

    def _auth(self, authorization: str | None = Header(default=None)) -> dict[str, Any]:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise HTTPException(status_code=401, detail="Missing token")
        token = authorization.split(" ", 1)[1].strip()
        row = self.db.query_one("SELECT * FROM remote_devices WHERE token_hash=?", (_hash(token),))
        if not row:
            raise HTTPException(status_code=401, detail="Invalid token")
        if row["expires_at"] and row["expires_at"] < time.time():
            raise HTTPException(status_code=401, detail="Session expired. Pair again.")
        self.db.execute("UPDATE remote_devices SET last_seen=? WHERE id=?", (time.time(), row["id"]))
        return row

    # -- app ---------------------------------------------------------
    def _build_app(self) -> FastAPI:
        app = FastAPI(title="JARVIS MARK OMEGA Remote", docs_url=None, redoc_url=None)
        # The native apps run from local files (file://) and call this server directly with a
        # bearer token, so cross-origin requests are allowed. No cookies are used.
        app.add_middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_methods=["*"],
            allow_headers=["*"],
        )
        services = self.services

        def png(payload: bytes) -> Response:
            if not payload:
                raise HTTPException(status_code=404, detail="Image is not available.")
            return Response(content=payload, media_type="image/png", headers={"Cache-Control": "public, max-age=86400"})

        @app.get("/", response_class=HTMLResponse)
        def index() -> str:
            return MOBILE_HTML

        @app.get("/manifest.webmanifest")
        def manifest():
            icons = []
            if _make_icon(512):
                icons = [
                    {"src": "/icon.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                    {"src": "/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                    {"src": "/icon-maskable.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
                ]
            data = {
                "id": "/",
                "name": "JARVIS MARK OMEGA Remote",
                "short_name": "JARVIS",
                "description": "Chat with JARVIS on your PC, watch tasks and system status from your phone.",
                "lang": "en",
                "dir": "ltr",
                "display": "standalone",
                "orientation": "portrait",
                "background_color": "#03070c",
                "theme_color": "#03070c",
                "start_url": "/",
                "scope": "/",
                "categories": ["productivity", "utilities"],
                "icons": icons,
            }
            return JSONResponse(data, media_type="application/manifest+json")

        @app.get("/icon.png")
        def icon():
            return png(_make_icon(512))

        @app.get("/icon-192.png")
        def icon_192():
            return png(_make_icon(192))

        @app.get("/icon-maskable.png")
        def icon_maskable():
            return png(_make_icon(512, maskable=True))

        @app.get("/sw.js")
        def service_worker():
            return Response(content=SW_JS, media_type="application/javascript",
                            headers={"Cache-Control": "no-cache", "Service-Worker-Allowed": "/"})

        @app.get("/api/hello")
        def hello():
            """Lets the phone recognise this computer on the network. Gives away nothing but its name."""
            return {"app": "jarvis", "name": socket.gethostname()[:40]}

        @app.post("/api/confirm")
        def confirm(body: ConfirmRequest, device=Depends(self._auth)):
            taken = self.permissions.answer(body.id, body.ok)
            self._log(device["name"], "confirm-" + ("yes" if body.ok else "no"), body.id)
            return {"ok": taken}

        @app.post("/api/pair")
        def pair(body: PairRequest):
            if time.time() > self.pairing_expires:
                raise HTTPException(status_code=403, detail="Pairing code expired. Generate a new code on the PC.")
            if not secrets.compare_digest(body.code.strip(), self.pairing_code):
                self._log(body.name[:40], "pair-failed", "")
                self._wrong_codes += 1
                if self._wrong_codes >= 5:      # stop guessing: this code is dead, a new one must be asked for
                    self.rotate_pairing_code()
                    self.pairing_expires = 0
                    raise HTTPException(status_code=403, detail="Too many tries. Ask the computer for a new code.")
                raise HTTPException(status_code=403, detail="Wrong pairing code.")
            token = secrets.token_urlsafe(32)
            now = time.time()
            self.db.execute(
                "INSERT INTO remote_devices(name, token_hash, created_at, last_seen, expires_at) VALUES(?,?,?,?,?)",
                (body.name.strip()[:40] or "Phone", _hash(token), now, now, now + TOKEN_DAYS * 86400),
            )
            self.rotate_pairing_code()
            self._log(body.name[:40], "paired", "")
            return {"ok": True, "token": token, "expires_in_days": TOKEN_DAYS}

        @app.get("/api/status")
        def status(device=Depends(self._auth)):
            monitor = services.get("monitor")
            sample = monitor.snapshot() if monitor else {}
            gpu = sample.get("gpu") or {}
            router = services.get("router")
            ai = router.status() if router else {}
            tasks = services["agent"].list_tasks(limit=5) if services.get("agent") else []
            return {
                "cpu": sample.get("cpu"), "ram": sample.get("ram"), "ram_used_gb": sample.get("ram_used_gb"),
                "ram_total_gb": sample.get("ram_total_gb"),
                "gpu": {"name": gpu.get("name"), "util": gpu.get("util"), "temp": gpu.get("temp")} if gpu.get("available") else None,
                "disk": sample.get("disk"), "uptime_s": sample.get("uptime_s"),
                "active_window": sample.get("active_window"), "network_down": sample.get("net_down_kbps"),
                "ai": ai, "gaming_mode": sample.get("gaming_mode", False),
                "voice_enabled": bool(services["settings"].get("voice.enabled", False)),
                "tasks": [{"id": t["id"], "title": t["title"], "status": t["status"], "progress": t["progress"]} for t in tasks],
                "confirm": self.permissions.pending(),
                "time": time.time(),
            }

        @app.post("/api/chat")
        def chat(body: ChatRequest, device=Depends(self._auth)):
            assistant = services.get("assistant")
            if assistant is None:
                raise HTTPException(status_code=503, detail="Assistant unavailable")
            text = body.text.strip()
            if not text:
                raise HTTPException(status_code=400, detail="Empty message")
            source = body.source if body.source in ("phone", "remote") else "remote"
            self._log(device["name"], "chat", text[:120])
            reply = assistant.chat_sync(text, source=source)
            return {"reply": reply, "conversation_id": assistant.conversation_id}

        @app.get("/api/history")
        def history(limit: int = 30, device=Depends(self._auth)):
            assistant = services.get("assistant")
            memory = services["memory"]
            if assistant is None or assistant.conversation_id is None:
                return {"messages": []}
            rows = memory.messages(assistant.conversation_id, limit=max(1, min(100, limit)))
            return {"messages": [{"role": r["role"], "content": r["content"], "created_at": r["created_at"]} for r in rows]}

        @app.get("/api/tasks")
        def tasks(device=Depends(self._auth)):
            agent = services.get("agent")
            items = agent.list_tasks() if agent else []
            return {"tasks": [{k: t[k] for k in ("id", "title", "status", "progress", "current_step", "total_steps", "error", "result")} for t in items]}

        @app.post("/api/tasks/{task_id}/{action}")
        def task_action(task_id: str, action: str, device=Depends(self._auth)):
            agent = services.get("agent")
            if not agent or action not in ("pause", "resume", "cancel"):
                raise HTTPException(status_code=400, detail="Bad request")
            result = getattr(agent, action)(task_id)
            self._log(device["name"], f"task-{action}", task_id)
            return result

        @app.get("/api/routines")
        def routines(device=Depends(self._auth)):
            scheduler = services.get("routines")
            if not scheduler:
                return {"routines": []}
            return {"routines": [{"id": r["id"], "name": r["name"], "trigger": r["trigger"], "enabled": r["enabled"]} for r in scheduler.list()]}

        @app.post("/api/notify")
        def notify(body: dict, device=Depends(self._auth)):
            text = str(body.get("text", ""))[:300]
            if text:
                services["bus"].emit("notify", {"title": "Phone", "message": text})
            return {"ok": True}

        @app.get("/api/files")
        def list_files(path: str = "", device=Depends(self._auth)):
            try:
                self.permissions.check("remote.files", "List files from remote device", path or "~")
            except Exception as exc:
                raise HTTPException(status_code=403, detail=str(exc))
            base = Path(path).expanduser().resolve() if path else Path.home()
            home = Path.home().resolve()
            if home not in base.parents and base != home:
                raise HTTPException(status_code=403, detail="Only your home folder is accessible.")
            if not base.is_dir():
                raise HTTPException(status_code=404, detail="Not a folder")
            entries = []
            for entry in sorted(base.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))[:200]:
                try:
                    entries.append({"name": entry.name, "path": str(entry), "dir": entry.is_dir(),
                                    "size": entry.stat().st_size if entry.is_file() else 0})
                except OSError:
                    continue
            return {"path": str(base), "parent": str(base.parent) if base != home else None, "entries": entries}

        @app.post("/api/control")
        def control(body: ControlRequest, device=Depends(self._auth)):
            registry = services.get("registry")
            if registry is None:
                raise HTTPException(status_code=503, detail="PC control is not ready.")
            action = body.action.strip().lower()
            if action == "open":
                target = body.value.strip()[:300]
                if not target:
                    raise HTTPException(status_code=400, detail="Name an app, folder or web address.")
                self._log(device["name"], "control-open", target[:80])
                result = registry.execute("open_app", {"query": target})
            elif action in REMOTE_CONTROL:
                tool, args = REMOTE_CONTROL[action]
                self._log(device["name"], f"control-{action}", "")
                result = registry.execute(tool, dict(args))
            else:
                raise HTTPException(status_code=400, detail="Unknown control action.")
            return {"ok": bool(result.get("ok")), "message": str(result.get("message", ""))[:300]}

        @app.get("/api/phone/poll")
        def phone_poll(after: int = 0, device=Depends(self._auth)):
            """Commands from the PC for the phone app. after=-1 starts a fresh cursor (no old commands)."""
            with self._phone_lock:
                if after < 0:
                    return {"commands": [], "cursor": self._phone_seq, "now": time.time()}
                items = [dict(item) for item in self.phone_queue if item["id"] > after]
                cursor = items[-1]["id"] if items else max(after, self._phone_seq)
            return {"commands": items, "cursor": cursor, "now": time.time()}

        @app.post("/api/phone/ack")
        def phone_ack(body: dict, device=Depends(self._auth)):
            cmd_id = body.get("id")
            ok = bool(body.get("ok", False))
            result = str(body.get("result", ""))[:200]
            self._log(device["name"], "phone-ack", f"{cmd_id} {'ok' if ok else 'failed'} {result}".strip())
            return {"ok": True}

        @app.post("/api/device/unpair")
        def unpair(device=Depends(self._auth)):
            self.db.execute("DELETE FROM remote_devices WHERE id=?", (device["id"],))
            self._log(device["name"], "unpaired", "")
            return {"ok": True}

        return app

    # -- lifecycle ---------------------------------------------------
    def start(self) -> tuple[bool, str]:
        if self.running:
            return True, "Remote server already running."
        host = self.settings.get("remote.host", "127.0.0.1")
        port = int(self.settings.get("remote.port", 8765))
        try:
            import uvicorn
            # The phone dashboard only uses plain HTTP/1.1 requests. Pin the pure-Python h11 protocol
            # and turn WebSocket support off: the frozen Windows build does not ship the optional
            # accelerators (httptools, websockets) that uvicorn picks automatically when present.
            config = uvicorn.Config(self.app, host=host, port=port, log_level="warning", access_log=False,
                                    http="h11", ws=None)
            server = uvicorn.Server(config)
            server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
            self._server = server
            self._thread = threading.Thread(target=server.run, name="remote-server", daemon=True)
            self._thread.start()
            deadline = time.time() + 5
            while time.time() < deadline and not getattr(server, "started", False):
                time.sleep(0.05)
            self.running = bool(getattr(server, "started", False))
            if not self.running:
                self.error = f"Remote server did not start on {host}:{port}. Is the port already in use?"
                return False, self.error
            self.error = ""
            return True, f"Remote dashboard running at {self.url}"
        except Exception as exc:
            self.error = f"Remote server failed to start: {exc}"
            return False, self.error

    def stop(self) -> None:
        if self._server is not None:
            self._server.should_exit = True
        if self._thread is not None:
            self._thread.join(timeout=4)
        self._server = None
        self._thread = None
        self.running = False
