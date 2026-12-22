"""Role-based model router with health checks, fallback and usage tracking."""
from __future__ import annotations

import time
from typing import Any, Iterator

from ..core.events import bus
from .providers import BaseProvider, ChatMessage, ProviderError, ProviderResponse, build_provider


class NoProviderError(Exception):
    pass


class ModelRouter:
    def __init__(self, settings, db):
        self.settings = settings
        self.db = db
        self._providers: dict[str, BaseProvider] = {}
        self.rebuild()

    # -- provider registry -------------------------------------------
    def rebuild(self) -> None:
        self._providers.clear()
        timeout = float(self.settings.get("ai.timeout", 90))
        for name, cfg in (self.settings.get("ai.providers", {}) or {}).items():
            key = self.settings.get_api_key(name)
            self._providers[name] = build_provider(name, cfg, key, timeout)

    def provider(self, name: str) -> BaseProvider:
        if name not in self._providers:
            self.rebuild()
        if name not in self._providers:
            raise NoProviderError(f"Unknown provider '{name}'.")
        # Refresh key/config in case they changed at runtime.
        cfg = self.settings.get(f"ai.providers.{name}", {}) or {}
        key = self.settings.get_api_key(name)
        current = self._providers[name]
        if current.api_key != key or current.config != cfg:
            self._providers[name] = build_provider(name, cfg, key, float(self.settings.get("ai.timeout", 90)))
        return self._providers[name]

    def provider_config(self, name: str) -> dict:
        return self.settings.get(f"ai.providers.{name}", {}) or {}

    def configured_providers(self, require_vision: bool = False) -> list[str]:
        out: list[str] = []
        for name, cfg in (self.settings.get("ai.providers", {}) or {}).items():
            if not cfg.get("enabled", True):
                continue
            try:
                prov = self.provider(name)
            except Exception:
                continue
            if not prov.available():
                continue
            if require_vision and not prov.supports_vision():
                continue
            out.append(name)
        return out

    def resolve(self, role: str = "chat", require_vision: bool = False) -> tuple[BaseProvider, str]:
        """Return (provider, model) for a role. Raises NoProviderError with guidance."""
        role_cfg = self.settings.get(f"ai.roles.{role}", {}) or {}
        chosen = role_cfg.get("provider") or ""
        candidates: list[tuple[str, str]] = []
        if chosen:
            candidates.append((chosen, role_cfg.get("model") or ""))
        active = self.settings.get("ai.active_provider", "")
        if active and active != chosen:
            candidates.append((active, ""))
        for name in self.settings.get("ai.fallback_order", []) or []:
            if name not in [c[0] for c in candidates]:
                candidates.append((name, ""))
        for name in self._providers:
            if name not in [c[0] for c in candidates]:
                candidates.append((name, ""))
        errors: list[str] = []
        for name, model in candidates:
            cfg = self.provider_config(name)
            if not cfg or not cfg.get("enabled", True):
                continue
            try:
                prov = self.provider(name)
            except Exception as exc:
                errors.append(str(exc))
                continue
            if not prov.available():
                if cfg.get("needs_key", True):
                    errors.append(f"{prov.label}: no API key")
                continue
            if require_vision and not prov.supports_vision():
                continue
            use_model = model or (cfg.get("vision_model") or cfg.get("model", "") if require_vision else cfg.get("model", ""))
            if not use_model:
                errors.append(f"{prov.label}: no model configured")
                continue
            return prov, use_model
        hint = "Add an API key in Settings > AI Providers, or start a local server (Ollama, LM Studio, llama.cpp)."
        detail = (" Tried: " + "; ".join(errors[:4])) if errors else ""
        raise NoProviderError(f"No AI provider is ready for role '{role}'. {hint}{detail}")

    # -- inference ---------------------------------------------------
    def _fallbacks(self, role: str, require_vision: bool) -> list[tuple[BaseProvider, str]]:
        first = self.resolve(role, require_vision)
        out = [first]
        for name in [first[0].name] + [p.name for p in self._providers.values()]:
            cfg = self.provider_config(name)
            if not cfg.get("enabled", True) or name in [o[0].name for o in out]:
                continue
            prov = self.provider(name)
            if not prov.available():
                continue
            if require_vision and not prov.supports_vision():
                continue
            model = (cfg.get("vision_model") or cfg.get("model", "")) if require_vision else cfg.get("model", "")
            if model:
                out.append((prov, model))
        return out

    def complete(self, role: str, messages: list[ChatMessage], tools: list[dict] | None = None,
                 temperature: float | None = None, max_tokens: int | None = None,
                 require_vision: bool = False, allow_fallback: bool = True) -> ProviderResponse:
        temperature = float(self.settings.get("ai.temperature", 0.6) if temperature is None else temperature)
        max_tokens = int(self.settings.get("ai.max_tokens", 2048) if max_tokens is None else max_tokens)
        if require_vision and not any(m.images() for m in messages):
            require_vision = False
        options = self._fallbacks(role, require_vision) if allow_fallback else [self.resolve(role, require_vision)]
        last_error: Exception | None = None
        for index, (prov, model) in enumerate(options):
            started = time.time()
            try:
                response = prov.complete(model, messages, tools, temperature, max_tokens)
                self.db.log_usage(prov.name, model, role, response.prompt_tokens, response.completion_tokens,
                                  int((time.time() - started) * 1000), True)
                if index > 0:
                    bus.emit("activity", f"Using fallback provider: {prov.label} ({model})")
                return response
            except ProviderError as exc:
                last_error = exc
                self.db.log_usage(prov.name, model, role, 0, 0, int((time.time() - started) * 1000), False, str(exc))
                bus.emit("activity", f"{prov.label} failed: {exc}")
                if not (allow_fallback and exc.retryable):
                    # Non-retryable (bad key, bad model) still tries the next provider.
                    continue
            except Exception as exc:  # defensive: provider bug
                last_error = exc
                self.db.log_usage(prov.name, model, role, 0, 0, int((time.time() - started) * 1000), False, str(exc))
        raise ProviderError(str(last_error) if last_error else "All providers failed.")

    def stream(self, role: str, messages: list[ChatMessage], temperature: float | None = None,
               max_tokens: int | None = None, require_vision: bool = False) -> Iterator[str]:
        temperature = float(self.settings.get("ai.temperature", 0.6) if temperature is None else temperature)
        max_tokens = int(self.settings.get("ai.max_tokens", 2048) if max_tokens is None else max_tokens)
        if require_vision and not any(m.images() for m in messages):
            require_vision = False
        options = self._fallbacks(role, require_vision)
        last_error: Exception | None = None
        for prov, model in options:
            started = time.time()
            produced = False
            try:
                for chunk in prov.stream(model, messages, temperature, max_tokens):
                    produced = True
                    yield chunk
                self.db.log_usage(prov.name, model, role, 0, 0, int((time.time() - started) * 1000), True)
                return
            except ProviderError as exc:
                last_error = exc
                self.db.log_usage(prov.name, model, role, 0, 0, int((time.time() - started) * 1000), False, str(exc))
                bus.emit("activity", f"{prov.label} failed: {exc}")
                if produced:
                    raise
        raise ProviderError(str(last_error) if last_error else "All providers failed.")

    # -- diagnostics -------------------------------------------------
    def health(self, name: str) -> tuple[bool, str]:
        try:
            prov = self.provider(name)
            return prov.health()
        except Exception as exc:
            return False, str(exc)

    def list_models(self, name: str) -> list[str]:
        try:
            return self.provider(name).list_models()
        except Exception:
            return []

    def status(self) -> dict[str, Any]:
        ready = self.configured_providers()
        role = self.settings.get("ai.roles.chat", {}) or {}
        active = role.get("provider") or (ready[0] if ready else "")
        model = ""
        if active:
            model = role.get("model") or self.provider_config(active).get("model", "")
        return {"ready": ready, "active": active, "model": model}

    def usage_summary(self) -> dict[str, Any]:
        row = self.db.query_one(
            "SELECT COUNT(*) AS calls, COALESCE(SUM(prompt_tokens),0) AS pt, COALESCE(SUM(completion_tokens),0) AS ct,"
            " COALESCE(SUM(CASE WHEN ok=0 THEN 1 ELSE 0 END),0) AS errors FROM usage") or {}
        by_provider = self.db.query(
            "SELECT provider, COUNT(*) AS calls, COALESCE(SUM(prompt_tokens+completion_tokens),0) AS tokens"
            " FROM usage GROUP BY provider ORDER BY calls DESC")
        recent = self.db.query("SELECT * FROM usage ORDER BY id DESC LIMIT 25")
        return {"totals": row, "by_provider": by_provider, "recent": recent}
