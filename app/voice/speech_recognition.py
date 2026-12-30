"""Speech-to-text engines: local faster-whisper and cloud OpenAI-compatible transcription."""
from __future__ import annotations

import io
import wave
from typing import Any

import httpx


def pcm_to_wav_bytes(pcm: bytes, sample_rate: int = 16000) -> bytes:
    buffer = io.BytesIO()
    with wave.open(buffer, "wb") as handle:
        handle.setnchannels(1)
        handle.setsampwidth(2)
        handle.setframerate(sample_rate)
        handle.writeframes(pcm)
    return buffer.getvalue()


class SpeechRecognizer:
    def __init__(self, settings, router=None):
        self.settings = settings
        self.router = router
        self._model = None
        self._model_name = ""
        self._lock = __import__("threading").Lock()
        self._local_available: bool | None = None

    def local_available(self) -> bool:
        if self._local_available is None:
            try:
                import faster_whisper  # noqa: F401
                self._local_available = True
            except Exception:
                self._local_available = False
        return bool(self._local_available)

    def backend(self) -> str:
        chosen = self.settings.get("voice.stt_backend", "auto")
        if chosen == "faster_whisper":
            return "faster_whisper" if self.local_available() else "none"
        if chosen == "cloud":
            return "cloud" if self._cloud_candidate() else "none"
        return "faster_whisper" if self.local_available() else ("cloud" if self._cloud_candidate() else "none")

    def _cloud_candidate(self) -> tuple[str, str, str] | None:
        """Return (label, base_url, api_key) of an OpenAI-compatible provider that supports transcription."""
        if self.router is None:
            return None
        preferred = ["groq", "openai"]
        for name, cfg in (self.settings.get("ai.providers", {}) or {}).items():
            if cfg.get("kind") != "openai_compat":
                continue
            if name not in preferred and not cfg.get("base_url", "").startswith("https://api.openai.com"):
                continue
            key = self.settings.get_api_key(name)
            if key:
                return name, cfg.get("base_url", "").rstrip("/"), key
        return None

    def _cloud_model(self, name: str) -> str:
        if name == "groq":
            return "whisper-large-v3-turbo"
        return "whisper-1"

    def status(self) -> dict[str, Any]:
        backend = self.backend()
        if backend == "faster_whisper":
            return {"available": True, "backend": "faster_whisper",
                    "detail": f"Local Whisper model '{self.settings.get('voice.whisper_model', 'base.en')}' (downloads on first use)."}
        if backend == "cloud":
            candidate = self._cloud_candidate()
            return {"available": True, "backend": "cloud",
                    "detail": f"Cloud transcription via {candidate[0] if candidate else '?'} ({self._cloud_model(candidate[0]) if candidate else ''})."}
        return {"available": False, "backend": "none",
                "detail": "No speech recognition available. Install faster-whisper (pip install faster-whisper) or add a Groq/OpenAI API key."}

    def transcribe(self, pcm: bytes, sample_rate: int = 16000) -> dict[str, Any]:
        backend = self.backend()
        if backend == "faster_whisper":
            result = self._transcribe_local(pcm, sample_rate)
            if result.get("ok") or backend != "cloud":
                return result
        if backend == "cloud" or self._cloud_candidate():
            return self._transcribe_cloud(pcm, sample_rate)
        return {"ok": False, "text": "", "error": self.status()["detail"]}

    def _load_local(self):
        name = self.settings.get("voice.whisper_model", "base.en")
        if self._model is not None and self._model_name == name:
            return self._model
        from faster_whisper import WhisperModel
        with self._lock:
            if self._model is None or self._model_name != name:
                import os
                model_dir = os.path.join(str(self.settings.home), "models")
                os.makedirs(model_dir, exist_ok=True)
                self._model = WhisperModel(name, device="cpu", compute_type="int8", cpu_threads=4, download_root=model_dir)
                self._model_name = name
        return self._model

    def _transcribe_local(self, pcm: bytes, sample_rate: int) -> dict[str, Any]:
        try:
            import numpy as np
            model = self._load_local()
            audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
            if sample_rate != 16000:
                # faster-whisper expects 16 kHz. Linear resample.
                target_len = int(len(audio) * 16000 / sample_rate)
                audio = np.interp(np.linspace(0, len(audio) - 1, target_len), np.arange(len(audio)), audio).astype(np.float32)
            language = self.settings.get("voice.language", "en") or None
            segments, _info = model.transcribe(audio, language=language, beam_size=1, vad_filter=False)
            text = " ".join(seg.text.strip() for seg in segments).strip()
            return {"ok": True, "text": text, "backend": "faster_whisper", "error": ""}
        except Exception as exc:
            return {"ok": False, "text": "", "backend": "faster_whisper", "error": f"Local transcription failed: {exc}"}

    def _transcribe_cloud(self, pcm: bytes, sample_rate: int) -> dict[str, Any]:
        candidate = self._cloud_candidate()
        if not candidate:
            return {"ok": False, "text": "", "backend": "cloud", "error": "No API provider with a key is available for cloud transcription."}
        name, base_url, key = candidate
        wav = pcm_to_wav_bytes(pcm, sample_rate)
        try:
            with httpx.Client(timeout=60) as client:
                resp = client.post(
                    f"{base_url}/audio/transcriptions",
                    headers={"Authorization": f"Bearer {key}"},
                    files={"file": ("speech.wav", wav, "audio/wav")},
                    data={"model": self._cloud_model(name), "language": self.settings.get("voice.language", "en") or "en"},
                )
            if resp.status_code >= 400:
                return {"ok": False, "text": "", "backend": "cloud", "error": f"{name} transcription failed (HTTP {resp.status_code}): {resp.text[:200]}"}
            data = resp.json()
            return {"ok": True, "text": str(data.get("text", "")).strip(), "backend": "cloud", "error": ""}
        except Exception as exc:
            return {"ok": False, "text": "", "backend": "cloud", "error": f"Cloud transcription failed: {exc}"}
