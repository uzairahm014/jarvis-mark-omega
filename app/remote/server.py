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
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel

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


class RemoteServer:
    def __init__(self, services: dict[str, Any]):
        self.services = services
        self.settings = services["settings"]
        self.db = services["db"]
        self.permissions = services["permissions"]
        self.pairing_code = f"{secrets.randbelow(1000000):06d}"
        self.pairing_expires = time.time() + 600
        self._server = None
        self._thread: threading.Thread | None = None
        self.app = self._build_app()
        self.running = False
        self.error = ""

    # -- helpers -----------------------------------------------------
    def rotate_pairing_code(self) -> str:
        self.pairing_code = f"{secrets.randbelow(1000000):06d}"
        self.pairing_expires = time.time() + 600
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

        @app.post("/api/pair")
        def pair(body: PairRequest):
            if time.time() > self.pairing_expires:
                raise HTTPException(status_code=403, detail="Pairing code expired. Generate a new code on the PC.")
            if not secrets.compare_digest(body.code.strip(), self.pairing_code):
                self._log(body.name[:40], "pair-failed", "")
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
            self._log(device["name"], "chat", text[:120])
            reply = assistant.chat_sync(text, source="remote")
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
            # The phone server has no WebSocket endpoints. Turning WebSocket support off avoids an
            # optional uvicorn import (websockets) that the frozen Windows build does not ship.
            config = uvicorn.Config(self.app, host=host, port=port, log_level="warning", access_log=False, ws=None)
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


SW_JS = r"""const CACHE = 'jarvis-remote-v1';
const SHELL = ['/', '/manifest.webmanifest', '/icon.png', '/icon-192.png', '/icon-maskable.png'];
self.addEventListener('install', e => {
  e.waitUntil(caches.open(CACHE).then(c => c.addAll(SHELL)).then(() => self.skipWaiting()));
});
self.addEventListener('activate', e => {
  e.waitUntil(caches.keys()
    .then(keys => Promise.all(keys.filter(k => k !== CACHE).map(k => caches.delete(k))))
    .then(() => self.clients.claim()));
});
self.addEventListener('fetch', e => {
  const req = e.request;
  if (req.method !== 'GET') return;
  const url = new URL(req.url);
  if (url.origin !== location.origin || url.pathname.startsWith('/api/')) return;
  e.respondWith(
    fetch(req).then(res => {
      const copy = res.clone();
      caches.open(CACHE).then(c => c.put(req, copy)).catch(() => {});
      return res;
    }).catch(() => caches.match(req).then(hit => hit || caches.match('/')))
  );
});
"""

MOBILE_HTML = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover, interactive-widget=resizes-content">
<meta name="theme-color" content="#03070c">
<meta name="color-scheme" content="dark">
<meta name="description" content="JARVIS MARK OMEGA on your phone: chat, system status, tasks and voice through your own PC.">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="JARVIS">
<meta name="apple-mobile-web-app-status-bar-style" content="black-translucent">
<link rel="apple-touch-icon" href="/icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="/icon-192.png">
<link rel="manifest" href="/manifest.webmanifest">
<title>JARVIS Remote</title>
<style>
:root{--bg:#03070c;--panel:rgba(10,22,34,.82);--line:rgba(0,212,255,.22);--cyan:#00d4ff;--ice:#8fe9ff;--txt:#dcefff;--dim:#6f8da3;--amber:#ffb020;--red:#ff4d5a}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
html,body{height:100%}
body{margin:0;background:radial-gradient(1200px 600px at 50% -10%,#082334 0%,#03070c 60%);color:var(--txt);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,sans-serif;min-height:100vh;min-height:100dvh;overscroll-behavior-y:contain}
header{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:10px;padding:calc(14px + env(safe-area-inset-top)) 16px 14px;background:rgba(3,7,12,.9);backdrop-filter:blur(12px);border-bottom:1px solid var(--line)}
.logo{width:30px;height:30px;border-radius:50%;border:2px solid var(--cyan);box-shadow:0 0 12px rgba(0,212,255,.6),inset 0 0 8px rgba(0,212,255,.5);display:grid;place-items:center;font-size:9px;letter-spacing:.5px;color:var(--cyan)}
header h1{font-size:14px;margin:0;letter-spacing:3px;font-weight:600}
header .state{margin-left:auto;font-size:10px;color:var(--dim);letter-spacing:1px;text-transform:uppercase}
.ibtn{border:1px solid var(--cyan);background:rgba(0,212,255,.14);color:var(--ice);border-radius:8px;padding:6px 9px;font-size:10px;letter-spacing:1px;font-weight:600}
main{padding:14px 14px 120px;max-width:720px;margin:0 auto}
.card{background:var(--panel);border:1px solid var(--line);border-radius:14px;padding:14px;margin-bottom:12px}
.card h2{margin:0 0 10px;font-size:11px;letter-spacing:2px;color:var(--ice);text-transform:uppercase;font-weight:600}
.metrics{display:grid;grid-template-columns:repeat(2,1fr);gap:10px}
.metric{padding:10px;border:1px solid rgba(0,212,255,.12);border-radius:10px;background:rgba(0,30,45,.35)}
.metric .label{font-size:9px;letter-spacing:1.5px;color:var(--dim);text-transform:uppercase}
.metric .value{font-size:22px;font-weight:600;margin-top:4px;font-variant-numeric:tabular-nums}
.bar{height:3px;background:rgba(0,212,255,.12);border-radius:2px;margin-top:8px;overflow:hidden}
.bar>i{display:block;height:100%;background:linear-gradient(90deg,var(--cyan),var(--ice))}
#messages{display:flex;flex-direction:column;gap:10px;min-height:80px}
.msg{max-width:88%;padding:10px 13px;border-radius:14px;font-size:14px;line-height:1.45;white-space:pre-wrap;word-break:break-word}
.msg.user{align-self:flex-end;background:linear-gradient(135deg,#0a5a78,#083a52);border:1px solid rgba(0,212,255,.35);border-bottom-right-radius:4px}
.msg.assistant{align-self:flex-start;background:rgba(10,26,40,.9);border:1px solid var(--line);border-bottom-left-radius:4px}
.msg.err{border-color:rgba(255,77,90,.6);color:#ffc4c9}
.composer{position:fixed;left:0;right:0;bottom:0;z-index:10;padding:10px 12px calc(10px + env(safe-area-inset-bottom));background:linear-gradient(180deg,transparent,rgba(3,7,12,.96) 28%);display:flex;gap:8px;align-items:flex-end}
.composer textarea{flex:1;resize:none;min-height:46px;max-height:130px;background:rgba(8,22,34,.95);border:1px solid var(--line);color:var(--txt);border-radius:14px;padding:12px 14px;font-size:16px;outline:none;font-family:inherit}
.composer button{width:46px;height:46px;border-radius:50%;border:1px solid var(--cyan);background:rgba(0,212,255,.12);color:var(--cyan);font-size:18px;display:grid;place-items:center;flex-shrink:0}
.composer button:active{background:rgba(0,212,255,.35)}
.composer button.rec{background:rgba(255,77,90,.2);border-color:var(--red);color:var(--red)}
.tasks .task{display:flex;align-items:center;gap:8px;padding:8px 0;border-bottom:1px solid rgba(0,212,255,.08);font-size:13px}
.tasks .task:last-child{border-bottom:0}
.pill{font-size:9px;padding:2px 7px;border-radius:20px;letter-spacing:1px;text-transform:uppercase;border:1px solid var(--line);color:var(--ice)}
.pill.completed{color:#71f0a8;border-color:rgba(113,240,168,.4)}.pill.failed,.pill.cancelled{color:var(--red);border-color:rgba(255,77,90,.4)}.pill.running{color:var(--amber);border-color:rgba(255,176,32,.4)}
.mini{font-size:11px;color:var(--dim);margin-top:8px;line-height:1.5}
.tbtn{border:1px solid var(--line);background:rgba(0,212,255,.08);color:var(--ice);border-radius:8px;padding:5px 9px;font-size:11px;margin-left:auto}
.hidden{display:none!important}
input.pair{width:100%;padding:13px;border-radius:12px;border:1px solid var(--line);background:rgba(8,22,34,.95);color:var(--txt);font-size:18px;letter-spacing:6px;text-align:center;outline:none;margin-bottom:10px}
input.pair.name{letter-spacing:0;font-size:16px;text-align:left}
button.primary{width:100%;padding:13px;border-radius:12px;border:1px solid var(--cyan);background:rgba(0,212,255,.16);color:var(--cyan);font-size:14px;letter-spacing:1px}
.netbar{position:fixed;left:0;right:0;bottom:calc(66px + env(safe-area-inset-bottom));z-index:9;background:rgba(40,26,4,.96);color:#ffcf7a;text-align:center;font-size:11px;letter-spacing:.5px;padding:8px 10px;border-top:1px solid rgba(255,176,32,.35);border-bottom:1px solid rgba(255,176,32,.35)}
.sheet{position:fixed;left:0;right:0;bottom:0;z-index:20;background:#061420;border-top:1px solid var(--line);border-radius:18px 18px 0 0;padding:18px 18px calc(18px + env(safe-area-inset-bottom));box-shadow:0 -12px 40px rgba(0,0,0,.6)}
.sheet h2{margin:0 0 8px;font-size:12px;letter-spacing:2px;color:var(--ice)}
.steps{margin:8px 0 0;padding-left:18px;font-size:13px;line-height:1.65}
.steps b{color:var(--ice)}
</style>
</head>
<body>
<header><div class="logo">Ω</div><h1>JARVIS REMOTE</h1><span class="state" id="conn">offline</span><button class="ibtn hidden" id="installBtn">INSTALL</button></header>
<main>
  <section id="pairCard" class="card hidden">
    <h2>Pair this device</h2>
    <p class="mini">On the PC open JARVIS, go to Settings → Remote Access and read the 6-digit pairing code (a QR code is next to it). Keep JARVIS on a private network such as your home Wi-Fi or Tailscale.</p>
    <input class="pair" id="code" inputmode="numeric" maxlength="6" placeholder="000000" autocomplete="one-time-code">
    <input class="pair name" id="devname" placeholder="Device name (e.g. iPhone or Galaxy)">
    <button class="primary" id="pairBtn">PAIR</button>
    <p class="mini" id="pairErr"></p>
    <p class="mini">iPhone or iPad: use Safari, then Share → Add to Home Screen. Android: use Chrome, then ⋮ → Add to Home screen (or Install app). JARVIS then opens full screen like an app.</p>
  </section>

  <div id="app" class="hidden">
    <section class="card">
      <h2>Computer status</h2>
      <div class="metrics">
        <div class="metric"><div class="label">CPU</div><div class="value" id="mCpu">–</div><div class="bar"><i id="bCpu" style="width:0"></i></div></div>
        <div class="metric"><div class="label">RAM</div><div class="value" id="mRam">–</div><div class="bar"><i id="bRam" style="width:0"></i></div></div>
        <div class="metric"><div class="label">GPU</div><div class="value" id="mGpu">–</div><div class="bar"><i id="bGpu" style="width:0"></i></div></div>
        <div class="metric"><div class="label">Disk</div><div class="value" id="mDisk">–</div><div class="bar"><i id="bDisk" style="width:0"></i></div></div>
      </div>
      <p class="mini" id="win"></p>
    </section>

    <section class="card">
      <h2>Conversation</h2>
      <div id="messages"></div>
    </section>

    <section class="card tasks">
      <h2>Tasks</h2>
      <div id="tasks"><p class="mini">No tasks.</p></div>
    </section>
  </div>
</main>

<div class="netbar hidden" id="netbar">No connection to your PC. Retrying…</div>

<div class="composer hidden" id="composer">
  <button id="micBtn" title="Voice">🎙</button>
  <textarea id="input" rows="1" placeholder="Ask JARVIS…" enterkeyhint="send" autocapitalize="sentences"></textarea>
  <button id="sendBtn" title="Send">➤</button>
</div>

<div class="sheet hidden" id="installHelp">
  <h2 id="helpTitle">INSTALL THE APP</h2>
  <div id="helpIOS">
    <p class="mini" style="margin-top:0">On iPhone or iPad, use Safari:</p>
    <ol class="steps">
      <li>Tap the <b>Share</b> button (the square with an arrow).</li>
      <li>Scroll the menu and tap <b>Add to Home Screen</b>.</li>
      <li>Tap <b>Add</b>. JARVIS opens full screen with its own icon.</li>
    </ol>
  </div>
  <div id="helpAndroid">
    <p class="mini" style="margin-top:0">On Android, use Chrome:</p>
    <ol class="steps">
      <li>Tap the <b>⋮</b> menu at the top right.</li>
      <li>Tap <b>Install app</b> or <b>Add to Home screen</b>.</li>
      <li>Tap <b>Install</b>. JARVIS opens full screen with its own icon.</li>
    </ol>
  </div>
  <button class="primary" id="helpClose" style="margin-top:14px">GOT IT</button>
</div>

<script>
const $ = id => document.getElementById(id);
let token = localStorage.getItem('jarvis_token') || '';
let recognition = null, recording = false, statusTimer = null;
const standalone = window.matchMedia('(display-mode: standalone)').matches || window.navigator.standalone === true;
const isIOS = /iphone|ipad|ipod/i.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1);

if ('serviceWorker' in navigator) {
  window.addEventListener('load', () => { navigator.serviceWorker.register('/sw.js').catch(() => {}); });
}

let deferredPrompt = null;
window.addEventListener('beforeinstallprompt', e => {
  e.preventDefault(); deferredPrompt = e;
  if (!standalone) $('installBtn').classList.remove('hidden');
});
window.addEventListener('appinstalled', () => { deferredPrompt = null; $('installBtn').classList.add('hidden'); });
if (!standalone) $('installBtn').classList.remove('hidden');
$('installBtn').onclick = async () => {
  if (deferredPrompt) {
    deferredPrompt.prompt();
    try { await deferredPrompt.userChoice; } catch (e) {}
    deferredPrompt = null; $('installBtn').classList.add('hidden');
    return;
  }
  $('helpIOS').classList.toggle('hidden', !isIOS);
  $('helpAndroid').classList.toggle('hidden', isIOS);
  $('helpTitle').textContent = isIOS ? 'ADD TO YOUR IPHONE' : 'INSTALL ON YOUR ANDROID PHONE';
  $('installHelp').classList.remove('hidden');
};
$('helpClose').onclick = () => $('installHelp').classList.add('hidden');

function setOnline(ok){ $('netbar').classList.toggle('hidden', ok); if (!ok) $('conn').textContent = 'offline'; }
window.addEventListener('offline', () => setOnline(false));
window.addEventListener('online', () => setOnline(true));

async function api(path, opts={}){
  opts.headers = Object.assign({'Content-Type':'application/json', 'Authorization':'Bearer ' + token}, opts.headers||{});
  const res = await fetch(path, opts);
  if(res.status === 401){ logout(); throw new Error('Session expired. Pair again.'); }
  const data = await res.json().catch(()=>({}));
  if(!res.ok) throw new Error(data.detail || ('HTTP ' + res.status));
  return data;
}
function logout(){ token=''; localStorage.removeItem('jarvis_token'); showPair(); }
function showPair(){ $('pairCard').classList.remove('hidden'); $('app').classList.add('hidden'); $('composer').classList.add('hidden'); $('conn').textContent='not paired'; }
function showApp(){ $('pairCard').classList.add('hidden'); $('app').classList.remove('hidden'); $('composer').classList.remove('hidden'); }

$('pairBtn').onclick = async () => {
  $('pairErr').textContent = '';
  try{
    const res = await fetch('/api/pair', {method:'POST', headers:{'Content-Type':'application/json'}, body: JSON.stringify({code: $('code').value, name: $('devname').value || 'Phone'})});
    const data = await res.json();
    if(!res.ok) throw new Error(data.detail || 'Pairing failed');
    token = data.token; localStorage.setItem('jarvis_token', token);
    startApp();
  }catch(e){ $('pairErr').textContent = e.message; }
};

function addMsg(role, text, err){
  const el = document.createElement('div');
  el.className = 'msg ' + role + (err ? ' err' : '');
  el.textContent = text;
  $('messages').appendChild(el);
  window.scrollTo({top: document.body.scrollHeight, behavior:'smooth'});
  return el;
}

async function refreshStatus(){
  try{
    const s = await api('/api/status');
    $('conn').textContent = 'online'; setOnline(true);
    $('mCpu').textContent = (s.cpu ?? '–') + '%'; $('bCpu').style.width = (s.cpu||0)+'%';
    $('mRam').textContent = (s.ram ?? '–') + '%'; $('bRam').style.width = (s.ram||0)+'%';
    if(s.gpu){ $('mGpu').textContent = (s.gpu.util ?? '–') + '%'; $('bGpu').style.width = (s.gpu.util||0)+'%'; } else { $('mGpu').textContent = 'n/a'; }
    if(s.disk){ $('mDisk').textContent = (s.disk.percent ?? '–') + '%'; $('bDisk').style.width = (s.disk.percent||0)+'%'; }
    const w = s.active_window || {};
    $('win').textContent = (w.title ? 'Active: ' + w.title + (w.process ? ' (' + w.process + ')' : '') : '') + (s.ai && s.ai.model ? '\nModel: ' + s.ai.model : '');
    renderTasks(s.tasks || []);
  }catch(e){ $('conn').textContent = 'offline'; setOnline(false); }
}
function renderTasks(tasks){
  const box = $('tasks');
  if(!tasks.length){ box.innerHTML = '<p class="mini">No tasks.</p>'; return; }
  box.innerHTML = '';
  tasks.forEach(t => {
    const row = document.createElement('div'); row.className = 'task';
    const pill = document.createElement('span'); pill.className = 'pill ' + t.status; pill.textContent = t.status;
    const name = document.createElement('span'); name.textContent = t.title + (t.progress ? ' · ' + Math.round(t.progress) + '%' : '');
    row.appendChild(pill); row.appendChild(name);
    if(t.status === 'running' || t.status === 'paused'){
      const btn = document.createElement('button'); btn.className='tbtn'; btn.textContent = t.status === 'running' ? 'PAUSE' : 'RESUME';
      btn.onclick = async () => { await api('/api/tasks/' + t.id + '/' + (t.status === 'running' ? 'pause' : 'resume'), {method:'POST'}); refreshStatus(); };
      row.appendChild(btn);
    }
    box.appendChild(row);
  });
}

async function send(){
  const text = $('input').value.trim();
  if(!text) return;
  $('input').value = ''; autoGrow();
  addMsg('user', text);
  const pending = addMsg('assistant', '…');
  $('sendBtn').disabled = true;
  try{
    const data = await api('/api/chat', {method:'POST', body: JSON.stringify({text})});
    pending.textContent = data.reply;
  }catch(e){ pending.textContent = 'Error: ' + e.message; pending.classList.add('err'); }
  $('sendBtn').disabled = false;
  window.scrollTo({top: document.body.scrollHeight, behavior:'smooth'});
}

function autoGrow(){ const i = $('input'); i.style.height = 'auto'; i.style.height = Math.min(130, i.scrollHeight) + 'px'; }
$('input').addEventListener('input', autoGrow);
$('input').addEventListener('keydown', e => { if(e.key === 'Enter' && !e.shiftKey){ e.preventDefault(); send(); } });
$('sendBtn').onclick = send;

$('micBtn').onclick = () => {
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  if(!SR){ alert('Voice input is not supported by this browser. Type your message instead.'); return; }
  if(recording){ recognition.stop(); return; }
  recognition = new SR(); recognition.lang = 'en-US'; recognition.interimResults = false; recognition.maxAlternatives = 1;
  recognition.onstart = () => { recording = true; $('micBtn').classList.add('rec'); };
  recognition.onend = () => { recording = false; $('micBtn').classList.remove('rec'); };
  recognition.onerror = () => { recording = false; $('micBtn').classList.remove('rec'); };
  recognition.onresult = ev => { $('input').value = ev.results[0][0].transcript; autoGrow(); send(); };
  recognition.start();
};

async function startApp(){
  try{
    await api('/api/status');
    showApp();
    const h = await api('/api/history?limit=30');
    $('messages').innerHTML = '';
    (h.messages || []).forEach(m => addMsg(m.role === 'user' ? 'user' : 'assistant', m.content));
    refreshStatus();
    if (statusTimer) clearInterval(statusTimer);
    statusTimer = setInterval(refreshStatus, 3000);
  }catch(e){ showPair(); }
}
if(token){ startApp(); } else { showPair(); }
</script>
</body>
</html>
"""
