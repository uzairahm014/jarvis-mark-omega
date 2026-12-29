"""Tests: wake word, speech helpers, remote server auth/endpoints, UI imports."""

import time

from fastapi.testclient import TestClient

from app.voice.speech_recognition import pcm_to_wav_bytes
from app.voice.speech_synthesis import SpeechSynthesizer
from app.voice.wakeword import WakeWordMatcher
from conftest import FakeRouter, text_response


def test_wake_word_matcher():
    matcher = WakeWordMatcher("jarvis")
    assert matcher.match("Hey JARVIS, open my browser") == (True, "open my browser")
    assert matcher.match("jarvis what time is it") == (True, "what time is it")
    assert matcher.match("hey jervis play music") == (True, "play music")
    assert matcher.match("please open the browser") == (False, "")
    assert matcher.match("") == (False, "")
    assert matcher.match("JARVIS")[0] is True


def test_clean_for_speech():
    from app.voice.service import clean_for_speech
    text = clean_for_speech("**Hello** sir! Here is `code` and a [link](https://example.com).\n```python\nprint(1)\n```")
    assert "**" not in text and "```" not in text and "https://" not in text
    assert "code block" in text and "Hello sir" in text
    long_text = clean_for_speech("Sentence one. " * 200)
    assert len(long_text) <= 903


def test_wav_header_for_pcm():
    pcm = b"\x00\x00" * 1600
    wav = pcm_to_wav_bytes(pcm, 16000)
    assert wav[:4] == b"RIFF" and wav[8:12] == b"WAVE"
    assert len(wav) == len(pcm) + 44


def test_synthesizer_voice_listing(ctx):
    synth = SpeechSynthesizer(ctx.settings, ctx.settings.home)
    voices = synth.all_voices()
    assert isinstance(voices, list)
    for voice in voices:
        assert voice["engine"] in ("edge", "sapi") and voice["name"]
    missing = synth.synthesize("")
    assert missing["ok"] is False


def test_sapi_synthesis_when_available(ctx):
    synth = SpeechSynthesizer(ctx.settings, ctx.settings.home)
    if not synth.sapi_voices():
        return  # no local Windows voices on this machine
    result = synth.synthesize("Systems online.", engine="sapi")
    assert result["ok"], result
    from pathlib import Path
    assert Path(result["path"]).exists() and Path(result["path"]).stat().st_size > 1000


# ---------------------------------------------------------------------------
# Remote server
# ---------------------------------------------------------------------------
def test_remote_pairing_and_auth(ctx, tmp_path):
    server = ctx.remote
    client = TestClient(server.app)
    assert client.get("/").status_code == 200
    assert "JARVIS REMOTE" in client.get("/").text
    assert client.get("/api/status").status_code == 401

    wrong = client.post("/api/pair", json={"code": "000000" if server.pairing_code != "000000" else "111111", "name": "Test"})
    assert wrong.status_code == 403

    code = server.pairing_code
    paired = client.post("/api/pair", json={"code": code, "name": "Test iPhone"})
    assert paired.status_code == 200
    token = paired.json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/status", headers=headers).status_code == 200
    # Pairing code rotates after use.
    assert server.pairing_code != code
    reuse = client.post("/api/pair", json={"code": code, "name": "Attacker"})
    assert reuse.status_code == 403
    assert client.get("/api/status", headers={"Authorization": "Bearer wrong"}).status_code == 401

    devices = ctx.db.query("SELECT * FROM remote_devices")
    assert len(devices) == 1 and devices[0]["name"] == "Test iPhone"
    assert devices[0]["token_hash"] != token  # only the hash is stored
    logs = ctx.db.query("SELECT * FROM remote_log")
    assert any(entry["action"] == "paired" for entry in logs)
    assert any(entry["action"] == "pair-failed" for entry in logs)


def test_remote_chat_status_tasks(ctx):
    server = ctx.remote
    client = TestClient(server.app)
    token = client.post("/api/pair", json={"code": server.pairing_code, "name": "Phone"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    sample = ctx.monitor.sample()
    status = client.get("/api/status", headers=headers).json()
    assert status["cpu"] is not None and status["ram"] is not None
    assert "tasks" in status

    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(text_response("Hello from the PC, sir."))
    reply = client.post("/api/chat", headers=headers, json={"text": "Hello JARVIS"})
    assert reply.status_code == 200
    assert reply.json()["reply"] == "Hello from the PC, sir."
    history = client.get("/api/history", headers=headers).json()["messages"]
    assert any(m["content"] == "Hello from the PC, sir." for m in history)

    tasks = client.get("/api/tasks", headers=headers)
    assert tasks.status_code == 200 and tasks.json()["tasks"] == []

    routines = client.get("/api/routines", headers=headers)
    assert routines.status_code == 200

    # Empty message is rejected; bad task action is rejected.
    assert client.post("/api/chat", headers=headers, json={"text": "  "}).status_code == 400
    assert client.post("/api/tasks/nope/explode", headers=headers).status_code == 400

    # Unpair revokes the device.
    assert client.post("/api/device/unpair", headers=headers).status_code == 200
    assert client.get("/api/status", headers=headers).status_code == 401


def test_remote_files_are_restricted(ctx, tmp_path):
    server = ctx.remote
    client = TestClient(server.app)
    token = client.post("/api/pair", json={"code": server.pairing_code, "name": "Phone"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    home = client.get("/api/files", headers=headers)
    assert home.status_code == 200
    import os
    drive = os.path.splitdrive(str(tmp_path))[0] + os.sep
    outside = client.get("/api/files", params={"path": drive}, headers=headers)
    assert outside.status_code == 403


def test_remote_server_starts_for_real(ctx, tmp_path):
    """Start the real uvicorn server on a free port and fetch the phone page."""
    import socket
    import urllib.request

    from app.remote.server import RemoteServer

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    ctx.settings.set("remote.host", "127.0.0.1", save=False)
    ctx.settings.set("remote.port", port, save=False)
    srv = RemoteServer(ctx.services)
    try:
        ok, message = srv.start()
        assert ok, message
        assert srv.running and srv.phone_ready is False
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5) as response:
            body = response.read().decode("utf-8")
        assert response.status == 200 and "JARVIS REMOTE" in body and "serviceWorker" in body
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/sw.js", timeout=5) as response:
            assert response.status == 200 and b"caches" in response.read()
    finally:
        srv.stop()
        ctx.settings.set("remote.port", 8765, save=False)
    assert srv.running is False


def test_remote_server_settings_default_localhost(ctx):
    assert ctx.settings.get("remote.host") == "127.0.0.1"
    assert ctx.settings.get("remote.port") == 8765


# ---------------------------------------------------------------------------
# UI imports (no display needed)
# ---------------------------------------------------------------------------
def test_ui_modules_import():
    from app.ui import theme, widgets, overlay, main_window
    from app.ui.views import command_view, earth_page, memory_view, plugins_view, routines_view, settings_view, setup_wizard, tasks_view, vision_view
    from app.ui.panels import monitor_panel
    assert theme.CYAN == "#00d4ff"
    assert callable(main_window.MainWindow)
    assert "JARVIS" in theme.QSS or "QPushButton" in theme.QSS
    for module in (command_view, earth_page, memory_view, plugins_view, routines_view, settings_view, setup_wizard, tasks_view, vision_view, monitor_panel, widgets, overlay):
        assert module is not None


def test_reactor_and_earth_assets_exist():
    from pathlib import Path
    import app.ui as ui_pkg
    assets = Path(ui_pkg.__file__).resolve().parent / "assets"
    for name in ("reactor.html", "earth.html", "earth_day.jpg", "earth_night.png"):
        path = assets / name
        assert path.exists() and path.stat().st_size > 500, name


def test_setup_wizard_pages_and_finish(ctx):
    import sys
    from PySide6.QtCore import QCoreApplication, Qt
    if QCoreApplication.instance() is None:
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_ShareOpenGLContexts, True)
        QCoreApplication.setAttribute(Qt.ApplicationAttribute.AA_UseSoftwareOpenGL, False)
    app = QCoreApplication.instance()
    if app is None:
        from PySide6.QtWidgets import QApplication
        app = QApplication(sys.argv[:1])
    from app.ui.views.setup_wizard import SetupWizard
    ctx.settings.set("app.first_run", True)
    wizard = SetupWizard(ctx)
    assert len(wizard.pages) == 6
    wizard._next()  # AI page
    wizard._next()  # voice page
    wizard._next()  # vision page
    wizard._next()  # permissions page
    wizard._next()  # finish page
    assert wizard.page_index == 5
    wizard._run_test()
    assert "System telemetry" in wizard.test_output.text()
    wizard._next()  # finish
    assert ctx.settings.get("app.first_run") is False
    wizard.deleteLater()


def test_all_tools_registered(ctx):
    names = set(ctx.registry.tools)
    expected = {
        "open_app", "close_app", "focus_window", "list_windows", "open_url", "web_search", "read_webpage",
        "mouse_move", "mouse_click", "type_text", "press_key", "hotkey", "clipboard", "search_files", "recent_files",
        "read_file", "write_file", "write_document", "move_file", "copy_file", "delete_file", "organise_downloads",
        "find_duplicates", "system_volume", "media_control", "notify", "run_command", "get_system_status",
        "memory_save", "memory_search", "memory_list", "memory_delete", "look_at_screen", "look_through_webcam",
        "start_agent_task", "research_topic", "create_routine", "list_routines", "set_reminder", "plugin_list",
        "plugin_run", "list_tasks", "control_task", "lock_screen", "stock_price", "mt5_status", "mt5_quote",
        "mt5_positions", "mt5_order", "mt5_close_all", "mt5_autotrade", "hand_gestures", "call_me",
        "phone_control",
    }
    missing = expected - names
    assert not missing, f"missing tools: {missing}"
    schemas = ctx.registry.schemas()
    assert all("name" in s and "description" in s and "parameters" in s for s in schemas)


def test_remote_pwa_manifest_and_icon(ctx):
    from fastapi.testclient import TestClient
    from app.remote.server import RemoteServer
    srv = RemoteServer(ctx.services)
    client = TestClient(srv.app)
    manifest = client.get("/manifest.webmanifest")
    assert manifest.status_code == 200
    body = manifest.json()
    assert body["short_name"] == "JARVIS" and body["display"] == "standalone"
    assert body["icons"][0]["src"] == "/icon.png"
    icon = client.get("/icon.png")
    assert icon.status_code == 200 and icon.content[:4] == b"\x89PNG" and len(icon.content) > 5000
    home = client.get("/")
    assert "apple-touch-icon" in home.text and "manifest.webmanifest" in home.text


def test_remote_pwa_service_worker_and_phone_icons(ctx):
    from io import BytesIO

    from fastapi.testclient import TestClient
    from PIL import Image

    from app.remote.server import RemoteServer
    srv = RemoteServer(ctx.services)
    client = TestClient(srv.app)

    sw = client.get("/sw.js")
    assert sw.status_code == 200
    assert "javascript" in sw.headers["content-type"]
    assert "fetch" in sw.text and "caches" in sw.text and "/api/" in sw.text

    manifest = client.get("/manifest.webmanifest").json()
    assert manifest["id"] == "/" and manifest["start_url"] == "/"
    icons = {icon["src"]: icon for icon in manifest["icons"]}
    assert icons["/icon.png"]["sizes"] == "512x512"
    assert icons["/icon-192.png"]["sizes"] == "192x192"
    assert icons["/icon-maskable.png"]["purpose"] == "maskable"
    for path, size in (("/icon.png", 512), ("/icon-192.png", 192), ("/icon-maskable.png", 512)):
        res = client.get(path)
        assert res.status_code == 200 and res.content[:4] == b"\x89PNG"
        assert Image.open(BytesIO(res.content)).size == (size, size)

    home = client.get("/").text
    assert "serviceWorker" in home and "/sw.js" in home
    assert "beforeinstallprompt" in home and "Add to Home Screen" in home and "Add to Home screen" in home
    assert "viewport-fit=cover" in home and "/icon-192.png" in home
    # Futuristic phone app: hologram canvas, tabs, PC control pad, task-done alerts.
    for marker in ('id="holo"', "HOLOGRAPHIC LINK", 'data-tab="chat"', 'data-tab="tasks"', 'data-action="lock"',
                   'id="openForm"', "TASK COMPLETE", "requestAnimationFrame(drawHolo)", 'id="toasts"',
                   "DRAG TO TURN", "PINCH TO ZOOM", "SWIPE TABS", "2× SCAN", "holoData.cpu", "pointerdown", "holoScan"):
        assert marker in home, marker


def test_remote_control_runs_pc_tools(ctx, monkeypatch):
    from fastapi.testclient import TestClient

    server = ctx.remote
    client = TestClient(server.app)
    token = client.post("/api/pair", json={"code": server.pairing_code, "name": "Phone"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}
    # Without a token the control endpoint is closed.
    assert client.post("/api/control", json={"action": "lock"}).status_code == 401

    calls = []

    def fake_execute(name, args=None):
        calls.append((name, dict(args or {})))
        return {"ok": True, "message": f"{name} done"}

    monkeypatch.setattr(ctx.registry, "execute", fake_execute)

    res = client.post("/api/control", headers=headers, json={"action": "volume_up"})
    assert res.status_code == 200 and res.json() == {"ok": True, "message": "system_volume done"}
    assert calls[-1] == ("system_volume", {"action": "up"})
    assert client.post("/api/control", headers=headers, json={"action": "lock"}).status_code == 200
    assert calls[-1] == ("lock_screen", {})
    assert client.post("/api/control", headers=headers, json={"action": "play_pause"}).status_code == 200
    assert calls[-1] == ("media_control", {"action": "play_pause"})
    assert client.post("/api/control", headers=headers, json={"action": "open", "value": "notepad"}).status_code == 200
    assert calls[-1] == ("open_app", {"query": "notepad"})

    # Unknown actions and an empty app name are rejected; a denied tool reports ok=False.
    assert client.post("/api/control", headers=headers, json={"action": "format_disk"}).status_code == 400
    assert client.post("/api/control", headers=headers, json={"action": "open", "value": "  "}).status_code == 400
    monkeypatch.setattr(ctx.registry, "execute", lambda name, args=None: {"ok": False, "denied": True, "message": "Denied by permissions."})
    denied = client.post("/api/control", headers=headers, json={"action": "volume_down"})
    assert denied.status_code == 200 and denied.json()["ok"] is False
    logs = ctx.db.query("SELECT * FROM remote_log")
    assert any(entry["action"] == "control-volume_up" for entry in logs)


def test_stock_price_tool(ctx, monkeypatch):
    import httpx

    class FakeReply:
        def raise_for_status(self):
            return None

        def json(self):
            return {"chart": {"result": [{"meta": {"regularMarketPrice": 213.4, "chartPreviousClose": 210.0, "currency": "USD"}}]}}

    seen = {}

    def fake_get(url, params=None, headers=None, timeout=None):
        seen["url"] = url
        return FakeReply()

    monkeypatch.setattr(httpx, "get", fake_get)
    result = ctx.registry.execute("stock_price", {"symbol": "aapl"})
    assert result["ok"] is True
    assert seen["url"].endswith("/AAPL")
    assert "AAPL: 213.40 USD" in result["message"] and "+3.40" in result["message"] and "▲" in result["message"]
    assert result["symbol"] == "AAPL" and result["price"] == 213.4
    bad = ctx.registry.execute("stock_price", {"symbol": "  "})
    assert bad["ok"] is False and "stock symbol" in bad["message"].lower()

    def boom(*args, **kwargs):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(httpx, "get", boom)
    fail = ctx.registry.execute("stock_price", {"symbol": "TSLA"})
    assert fail["ok"] is False and "TSLA" in fail["message"]


def test_native_mobile_projects_and_workflow_exist():
    from pathlib import Path

    root = Path(__file__).resolve().parents[1]
    checks = {
        # The local app bundled in every native shell: boot screen, hologram, voice, gestures, brain.
        "mobile/web/index.html": ['id="boot"', 'id="holo"', "holo.js", "brain.js", 'id="pair"', 'id="pScan"'],
        "mobile/web/holo.js": ["window.jarvisNative", "function ncall", "postMessage", "requestAnimationFrame"],
        "mobile/web/brain.js": ["source: 'phone'", "/api/phone/poll", "/api/phone/ack", "text.pollinations.ai",
                                "WAKE_RE", "open_palm", "thumb_up", "/api/pair", "function boot"],
        "mobile/android/app/src/main/java/com/jarvis/markomega/MainActivity.java": [
            "class MainActivity", "ScanContract", "file:///android_asset/index.html", "new Bridge("],
        "mobile/android/app/src/main/java/com/jarvis/markomega/Bridge.java": ["SpeechRecognizer", "TextToSpeech", "onQrResult"],
        "mobile/android/app/src/main/java/com/jarvis/markomega/HandGestures.java": [
            "com.google.mediapipe.tasks", "HandLandmarker", "res.landmarks()", "thumb_up", "hand_landmarker.task"],
        "mobile/android/app/src/main/AndroidManifest.xml": ["android.permission.INTERNET", "android.permission.CAMERA",
                                                            "android.permission.RECORD_AUDIO", "usesCleartextTraffic"],
        "mobile/android/app/build.gradle": ["com.google.mediapipe:tasks-vision", "com.journeyapps:zxing-android-embedded",
                                           "JARVIS_ANDROID_KEYSTORE", 'versionName "1.0.18"', "versionCode 18"],
        "mobile/android/settings.gradle": ["include ':app'"],
        "mobile/ios/project.yml": ["JarvisRemote", "CODE_SIGNING_ALLOWED: NO", "NSAllowsLocalNetworking",
                                   'MARKETING_VERSION: "1.0.18"', "../web", "../apple/Jarvis"],
        "mobile/macos/project.yml": ["JarvisMac", "com.jarvis.markomega.mac", 'MARKETING_VERSION: "1.0.18"',
                                     "../web", "../apple/Jarvis"],
        "mobile/apple/Jarvis/JarvisApp.swift": ["@main", "JarvisRootView()"],
        "mobile/apple/Jarvis/RootView.swift": ["WKWebView", 'subdirectory: "web"', "JarvisBridge"],
        "mobile/apple/Jarvis/JarvisSpeech.swift": ["SFSpeechRecognizer", "AVSpeechSynthesizer"],
        "mobile/apple/Jarvis/JarvisBridge.swift": ["scanQr", "gestures", "openUrl", "func onVolume"],
        "mobile/apple/Jarvis/JarvisCamera.swift": ["VNDetectHumanHandPoseRequest", "VNDetectBarcodesRequest", "thumb_up"],
        "mobile/scripts/make_icons.py": ["def android", "def ios", "def macos", "AppIcon.appiconset"],
        ".github/workflows/mobile.yml": ["macos-15-intel", "assembleRelease", "xcodegen generate", "JarvisMac",
                                         "JARVIS-Android.apk", "JARVIS-iOS-unsigned.ipa", "JARVIS-macOS-unsigned.zip",
                                         "hand_landmarker.task", "ANDROID_KEYSTORE_BASE64", "apksigner"],
    }
    for rel, markers in checks.items():
        text = (root / rel).read_text(encoding="utf-8")
        for marker in markers:
            assert marker in text, f"{marker} missing from {rel}"
    assert (root / "mobile/README.md").exists()


def test_free_ai_provider_needs_no_key(monkeypatch):
    import httpx
    import pytest
    from app.ai.providers import ChatMessage, FreeAIProvider, ProviderError

    provider = FreeAIProvider("free", {"label": "Free AI (no key)", "base_url": "https://text.pollinations.ai",
                                        "model": "openai", "needs_key": False})
    seen = {}

    class Reply:
        def __init__(self, status=200, text="Systems online, sir.", headers=None):
            self.status_code = status
            self.text = text
            self.headers = headers or {}

    class Client:
        reply = Reply()

        def __init__(self, *a, **k):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get(self, url, params=None, headers=None):
            seen["url"] = url
            seen["params"] = params
            return Client.reply

    monkeypatch.setattr(httpx, "Client", Client)
    res = provider.complete("openai", [ChatMessage("system", "You are JARVIS."), ChatMessage("user", "Are you online?")])
    assert res.content == "Systems online, sir." and res.provider == "free"
    assert seen["url"].endswith("text.pollinations.ai/User%3A%20Are%20you%20online%3F")
    assert seen["params"] == {"model": "openai", "system": "You are JARVIS."}

    Client.reply = Reply(429, "Too many requests. Please wait 42 seconds", {"Retry-After": "42"})
    with pytest.raises(ProviderError) as info:
        provider.complete("openai", [ChatMessage("user", "hi")])
    assert info.value.retryable and "42 seconds" in str(info.value)

    Client.reply = Reply(200, "<html><body>Just a moment...</body></html>")
    with pytest.raises(ProviderError):
        provider.complete("openai", [ChatMessage("user", "hi")])


def test_free_ai_provider_is_configured(ctx):
    cfg = ctx.settings.get("ai.providers.free")
    assert cfg and cfg["kind"] == "free" and cfg["needs_key"] is False and cfg["enabled"] is True
    assert "free" in ctx.settings.get("ai.fallback_order")
    router = ctx.router
    provider = router.provider("free")
    assert provider.kind == "free"


def test_phone_chat_source_poll_push_and_ack(ctx):
    from fastapi.testclient import TestClient

    server = ctx.remote
    client = TestClient(server.app)
    token = client.post("/api/pair", json={"code": server.pairing_code, "name": "Pixel"}).json()["token"]
    headers = {"Authorization": f"Bearer {token}"}

    # The native app loads from local files, so cross-origin requests must be allowed.
    pre = client.options("/api/chat", headers={"Origin": "null", "Access-Control-Request-Method": "POST",
                                                "Access-Control-Request-Headers": "authorization,content-type"})
    assert pre.status_code == 200 and pre.headers.get("access-control-allow-origin") == "*"

    fake = FakeRouter()
    ctx.assistant.router = fake
    fake.queue(text_response("At your service, sir."))
    reply = client.post("/api/chat", headers=headers, json={"text": "Hello", "source": "phone"})
    assert reply.status_code == 200 and reply.json()["reply"] == "At your service, sir."
    # The main answer call (not the title call) tells the model the user is on the phone.
    systems = ["\n".join(m.text() for m in c["messages"] if m.role == "system") for c in fake.calls]
    assert any("talking to you through: phone" in s and "spoken-friendly" in s for s in systems)

    # A fresh poll (after=-1) returns only a cursor, so old commands never replay.
    first = client.get("/api/phone/poll", params={"after": -1}, headers=headers).json()
    assert first["commands"] == [] and isinstance(first["cursor"], int)
    cursor = first["cursor"]

    # The assistant tool queues real phone actions; the phone polls and acknowledges them.
    res = ctx.registry.execute("phone_control", {"action": "say", "value": "Dinner is ready, sir."})
    assert res["ok"] is True and "Pixel" in res["message"]
    assert ctx.registry.execute("phone_control", {"action": "timer", "value": "90"})["ok"] is True
    assert ctx.registry.execute("phone_control", {"action": "flashlight", "on": True})["ok"] is True
    assert ctx.registry.execute("phone_control", {"action": "explode", "value": "x"})["ok"] is False

    polled = client.get("/api/phone/poll", params={"after": cursor}, headers=headers).json()
    cmds = [c["cmd"] for c in polled["commands"]]
    assert cmds == ["say", "timer", "flashlight"]
    assert polled["commands"][0]["args"] == {"text": "Dinner is ready, sir."}
    assert polled["commands"][1]["args"] == {"seconds": 90}
    assert polled["commands"][2]["args"] == {"on": True}
    assert polled["cursor"] == polled["commands"][-1]["id"]
    again = client.get("/api/phone/poll", params={"after": polled["cursor"]}, headers=headers).json()
    assert again["commands"] == []
    ack = client.post("/api/phone/ack", headers=headers, json={"id": polled["cursor"], "ok": True, "result": "flashed"})
    assert ack.status_code == 200 and ack.json() == {"ok": True}
    logs = ctx.db.query("SELECT * FROM remote_log")
    assert any(entry["action"] == "phone-ack" for entry in logs)
    assert client.get("/api/phone/poll").status_code == 401


def test_remote_phone_link_and_qr(ctx, monkeypatch):
    from app.remote import server as remote_module

    monkeypatch.setattr(remote_module, "lan_ip", lambda: "192.168.10.25")
    ctx.settings.set("remote.host", "127.0.0.1", save=False)
    try:
        assert ctx.remote.phone_url == "http://127.0.0.1:8765"
        assert ctx.remote.phone_ready is False
        ctx.settings.set("remote.host", "0.0.0.0", save=False)
        assert ctx.remote.phone_url == "http://192.168.10.25:8765"
        assert ctx.remote.phone_ready is False  # the server itself is not running in tests
    finally:
        ctx.settings.set("remote.host", "127.0.0.1", save=False)
    png = remote_module.qr_png("http://192.168.10.25:8765")
    assert png[:4] == b"\x89PNG" and len(png) > 300
