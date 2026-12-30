"""Configuration store for J.A.R.V.I.S. MARK OMEGA.

Settings live in ``<data_dir>/config.json``. API keys live in
``<data_dir>/secrets.json`` so they never mix with shareable settings.
The data directory defaults to ``~/.jarvis_mark_omega`` and can be
overridden with the ``JARVIS_HOME`` environment variable.
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any

DEFAULTS: dict[str, Any] = {
    "app": {
        "first_run": True,
        "theme": "omega",
        "desktop_notifications": True,
        "always_on_top": False,
        "quiet_hours": {"enabled": False, "start": "22:00", "end": "07:00"},
    },
    "ai": {
        "roles": {
            "chat": {"provider": "", "model": ""},
            "fast": {"provider": "", "model": ""},
            "reasoning": {"provider": "", "model": ""},
            "vision": {"provider": "", "model": ""},
            "coding": {"provider": "", "model": ""},
            "research": {"provider": "", "model": ""},
        },
        "active_provider": "openai",
        "fallback_order": ["openai", "openrouter", "groq", "deepseek", "ollama", "lmstudio", "llamacpp", "anthropic", "gemini", "free"],
        "temperature": 0.6,
        "max_tokens": 2048,
        "max_tool_iterations": 8,
        "timeout": 90,
        "providers": {
            "openai": {
                "label": "OpenAI", "kind": "openai_compat", "base_url": "https://api.openai.com/v1",
                "model": "gpt-4o-mini", "vision_model": "gpt-4o-mini", "needs_key": True, "enabled": True,
            },
            "openrouter": {
                "label": "OpenRouter", "kind": "openai_compat", "base_url": "https://openrouter.ai/api/v1",
                "model": "openai/gpt-4o-mini", "vision_model": "openai/gpt-4o-mini", "needs_key": True, "enabled": True,
            },
            "groq": {
                "label": "Groq", "kind": "openai_compat", "base_url": "https://api.groq.com/openai/v1",
                "model": "llama-3.3-70b-versatile", "vision_model": "", "needs_key": True, "enabled": True,
            },
            "deepseek": {
                "label": "DeepSeek", "kind": "openai_compat", "base_url": "https://api.deepseek.com/v1",
                "model": "deepseek-chat", "vision_model": "", "needs_key": True, "enabled": True,
            },
            "ollama": {
                "label": "Ollama (local)", "kind": "openai_compat", "base_url": "http://127.0.0.1:11434/v1",
                "model": "llama3.2", "vision_model": "", "needs_key": False, "enabled": True,
            },
            "lmstudio": {
                "label": "LM Studio (local)", "kind": "openai_compat", "base_url": "http://127.0.0.1:1234/v1",
                "model": "local-model", "vision_model": "", "needs_key": False, "enabled": True,
            },
            "llamacpp": {
                "label": "llama.cpp server (local)", "kind": "openai_compat", "base_url": "http://127.0.0.1:8080/v1",
                "model": "local-model", "vision_model": "", "needs_key": False, "enabled": True,
            },
            "anthropic": {
                "label": "Anthropic", "kind": "anthropic", "base_url": "https://api.anthropic.com",
                "model": "claude-3-5-haiku-latest", "vision_model": "claude-3-5-haiku-latest", "needs_key": True, "enabled": True,
            },
            "gemini": {
                "label": "Google Gemini", "kind": "gemini", "base_url": "https://generativelanguage.googleapis.com",
                "model": "gemini-2.0-flash", "vision_model": "gemini-2.0-flash", "needs_key": True, "enabled": True,
            },
            "free": {
                # No account and no key. Public endpoint, about one answer every 45 seconds per network.
                # General chat only (no tool calling); used as the last fallback.
                "label": "Free AI (no key)", "kind": "free", "base_url": "https://text.pollinations.ai",
                "model": "openai", "vision_model": "", "needs_key": False, "enabled": True,
            },
        },
    },
    "voice": {
        "enabled": False,
        "wake_enabled": False,
        "wake_word": "jarvis",
        "stt_backend": "auto",           # auto | faster_whisper | cloud
        "whisper_model": "base.en",
        "language": "en",
        "tts_backend": "auto",           # auto | edge | sapi
        "tts_voice": "",
        "tts_rate": 0,
        "tts_volume": 100,
        "input_device": "",
        "output_device": "",
        "vad_threshold": 0.015,
        "silence_ms": 900,
        "character": "jarvis",
        "barge_in": True,
        "followup_seconds": 8,
    },
    "vision": {
        "webcam_index": 0,
        "face_recognition": False,
        "gestures": False,
        "screen_allowed": True,
        "gesture_confidence": 0.7,
        "think_before_gesture_confirm": True,
    },
    "permissions": {
        # mode per permission: "allow" | "ask" | "deny"
        "rules": {
            "app.launch": "allow",
            "app.close": "ask",
            "files.read": "allow",
            "files.write": "allow",
            "files.delete": "ask",
            "terminal.execute": "ask",
            "terminal.admin": "deny",
            "mouse_keyboard": "allow",
            "browser.open": "allow",
            "browser.download": "ask",
            "screen.capture": "allow",
            "webcam": "ask",
            "microphone": "allow",
            "system.volume": "allow",
            "system.media": "allow",
            "system.startup": "ask",
            "system.notification": "allow",
            "process.kill": "ask",
            "install.software": "deny",
            "message.send": "ask",
            "purchase": "deny",
            "security.change": "deny",
            "remote.files": "ask",
            "plugin.install": "ask",
            "trading.read": "allow",
            "trading.trade": "ask",
            "trading.auto": "ask",
            "gestures.control": "ask",
            "alerts.call": "ask",
        }
    },
    "memory": {"enabled": True, "max_context_memories": 8},
    "monitoring": {
        "interval": 4.0,
        "gaming_interval": 5.0,
        "alerts": {"cpu": 92, "ram": 92, "gpu_temp": 84},
        "gaming_mode": False,
    },
    "remote": {"enabled": False, "host": "127.0.0.1", "port": 8765},
    "trading": {
        # MetaTrader 5. OFF by default. Live (real money) accounts also need allow_live.
        "enabled": False,
        "allow_live": False,
        "symbol": "XAUUSD",
        "lot": 0.01,
        "max_lot": 0.10,
        "sl_usd": 6.0,
        "tp_usd": 12.0,
        "max_spread": 0.8,
        "timeframe": "M5",
        "fast": 9,
        "slow": 21,
        "poll_seconds": 5.0,
        "magic": 777001,
    },
    "alerts": {"call_enabled": False, "twilio_sid": "", "twilio_from": "", "call_to": ""},
    "user": {"town": ""},
    "automation": {"enabled": True},
    "researcher": {"max_sources": 5, "max_pages": 4, "timeout": 20},
}


def data_dir() -> Path:
    override = os.environ.get("JARVIS_HOME")
    base = Path(override) if override else Path.home() / ".jarvis_mark_omega"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _deep_merge(base: dict, extra: dict) -> dict:
    out = copy.deepcopy(base)
    for key, value in extra.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


class Settings:
    """Thread-safe settings with dotted access."""

    def __init__(self, home: Path | None = None):
        self.home = Path(home) if home else data_dir()
        self.home.mkdir(parents=True, exist_ok=True)
        self.path = self.home / "config.json"
        self.secrets_path = self.home / "secrets.json"
        self._lock = threading.RLock()
        self._data: dict[str, Any] = copy.deepcopy(DEFAULTS)
        self._secrets: dict[str, str] = {}
        self.load()

    # -- persistence -------------------------------------------------
    def load(self) -> None:
        with self._lock:
            if self.path.exists():
                try:
                    stored = json.loads(self.path.read_text(encoding="utf-8"))
                    self._data = _deep_merge(DEFAULTS, stored)
                    if self._data["monitoring"]["interval"] == 1.5:      # the old default, meant for on-screen graphs
                        self._data["monitoring"]["interval"] = 4.0
                except Exception:
                    self._data = copy.deepcopy(DEFAULTS)
            else:
                self._data = copy.deepcopy(DEFAULTS)
                self.save()
            if self.secrets_path.exists():
                try:
                    self._secrets = dict(json.loads(self.secrets_path.read_text(encoding="utf-8")))
                except Exception:
                    self._secrets = {}

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
            os.replace(tmp, self.path)

    def save_secrets(self) -> None:
        with self._lock:
            self.secrets_path.write_text(json.dumps(self._secrets, indent=2), encoding="utf-8")

    # -- access ------------------------------------------------------
    def get(self, key: str, default: Any = None) -> Any:
        with self._lock:
            node: Any = self._data
            for part in key.split("."):
                if isinstance(node, dict) and part in node:
                    node = node[part]
                else:
                    return default
            return node

    def set(self, key: str, value: Any, save: bool = True) -> None:
        with self._lock:
            parts = key.split(".")
            node = self._data
            for part in parts[:-1]:
                node = node.setdefault(part, {})
            node[parts[-1]] = value
            if save:
                self.save()

    def update(self, values: dict[str, Any]) -> None:
        with self._lock:
            self._data = _deep_merge(self._data, values)
            self.save()

    def reset_section(self, section: str) -> None:
        with self._lock:
            self._data[section] = copy.deepcopy(DEFAULTS[section])
            self.save()

    # -- secrets -----------------------------------------------------
    def set_api_key(self, provider: str, key: str) -> None:
        with self._lock:
            if key:
                self._secrets[provider] = key
            else:
                self._secrets.pop(provider, None)
            self.save_secrets()

    def get_api_key(self, provider: str) -> str:
        with self._lock:
            if provider in self._secrets:
                return self._secrets[provider]
        return os.environ.get(f"JARVIS_{provider.upper()}_API_KEY", "") or os.environ.get(f"{provider.upper()}_API_KEY", "")

    def has_api_key(self, provider: str) -> bool:
        return bool(self.get_api_key(provider))

    def masked_key(self, provider: str) -> str:
        key = self.get_api_key(provider)
        if not key:
            return ""
        return f"{key[:4]}...{key[-4:]}" if len(key) > 10 else "****"


_GLOBAL: Settings | None = None


def get_settings() -> Settings:
    global _GLOBAL
    if _GLOBAL is None:
        _GLOBAL = Settings()
    return _GLOBAL


def set_global_settings(settings: Settings) -> None:
    global _GLOBAL
    _GLOBAL = settings
