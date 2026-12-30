"""Text-to-speech engines: Windows SAPI (built in) and edge-tts (neural, optional)."""
from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import tempfile
import threading
from pathlib import Path
from typing import Any


def _ps_quote(text: str) -> str:
    return "'" + text.replace("'", "''") + "'"


class SpeechSynthesizer:
    def __init__(self, settings, home: Path):
        self.settings = settings
        self.home = Path(home)
        self.cache_dir = self.home / "tts"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._sapi_voices: list[dict[str, str]] | None = None
        self._edge_available: bool | None = None

    # -- capability checks -------------------------------------------
    def edge_available(self) -> bool:
        if self._edge_available is None:
            try:
                import edge_tts  # noqa: F401
                self._edge_available = True
            except Exception:
                self._edge_available = False
        return bool(self._edge_available)

    def sapi_voices(self) -> list[dict[str, str]]:
        if self._sapi_voices is not None:
            return self._sapi_voices
        if os.name != "nt":
            self._sapi_voices = []
            return []
        script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            "$s.GetInstalledVoices() | ForEach-Object { $v = $_.VoiceInfo; \"$($v.Name)|$($v.Culture)|$($v.Gender)\" }"
        )
        try:
            result = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
                                    capture_output=True, text=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            voices = []
            for line in result.stdout.splitlines():
                parts = line.strip().split("|")
                if len(parts) >= 2 and parts[0]:
                    voices.append({"name": parts[0], "culture": parts[1], "gender": parts[2] if len(parts) > 2 else ""})
            self._sapi_voices = voices
        except Exception:
            self._sapi_voices = []
        return self._sapi_voices

    def edge_voices(self) -> list[dict[str, str]]:
        if not self.edge_available():
            return []
        try:
            import edge_tts
            voices = asyncio.run(edge_tts.list_voices())
            out = []
            for v in voices:
                short = v.get("ShortName", "")
                if short.startswith("en-") or short.startswith("en_"):
                    out.append({"name": short, "culture": v.get("Locale", ""), "gender": v.get("Gender", "")})
            out.sort(key=lambda x: x["name"])
            return out
        except Exception:
            return []

    def all_voices(self) -> list[dict[str, str]]:
        voices = [dict(v, engine="edge") for v in self.edge_voices()]
        voices += [dict(v, engine="sapi") for v in self.sapi_voices()]
        return voices

    # -- synthesis ---------------------------------------------------
    def synthesize(self, text: str, engine: str = "auto", voice: str = "") -> dict[str, Any]:
        """Return {'ok', 'path', 'engine', 'message'}."""
        text = (text or "").strip()
        if not text:
            return {"ok": False, "message": "No text to speak."}
        engine = (engine or "auto").lower()
        rate = int(self.settings.get("voice.tts_rate", 0) or 0)
        if engine == "auto":
            engine = "edge" if (self.edge_available() and (voice and not self._is_sapi_voice(voice) or not voice)) else "sapi"
            if engine == "sapi" and not self.sapi_voices() and self.edge_available():
                engine = "edge"
        if engine == "edge":
            if not self.edge_available():
                if self.sapi_voices():
                    engine = "sapi"
                else:
                    return {"ok": False, "message": "No TTS engine available. Install edge-tts (pip install edge-tts) or use Windows SAPI voices."}
            else:
                from .character import DEFAULT, VOICES
                name, pitch, pace, strength = VOICES.get(self.settings.get("voice.character", DEFAULT), VOICES[DEFAULT])
                if voice and not self._is_sapi_voice(voice):
                    name = voice
                result = self._edge_synthesize(text, name, rate * 10 + pace, pitch, strength)
                if result.get("ok"):
                    return result
                # Fall back to SAPI.
                if self.sapi_voices():
                    return self._sapi_synthesize(text, voice if self._is_sapi_voice(voice) else "", rate)
                return result
        return self._sapi_synthesize(text, voice if self._is_sapi_voice(voice) else "", rate)

    def _is_sapi_voice(self, voice: str) -> bool:
        return any(v["name"].lower() == voice.lower() for v in self.sapi_voices())

    def _edge_synthesize(self, text: str, voice: str, rate: int, pitch: str = "+0Hz", strength: float = 0.0) -> dict[str, Any]:
        try:
            import edge_tts
            out = self.cache_dir / "speech_edge.mp3"
            out.unlink(missing_ok=True)      # never play an older sentence after a failure
            rate_str = f"{max(-50, min(100, rate)):+d}%"
            async def _run():
                communicate = edge_tts.Communicate(text, voice, rate=rate_str, pitch=pitch)
                await communicate.save(str(out))
            error: list[BaseException] = []

            def runner():
                try:
                    asyncio.run(_run())
                except BaseException as exc:  # network errors etc.
                    error.append(exc)

            thread = threading.Thread(target=runner, daemon=True)
            thread.start()
            thread.join(timeout=25)
            if error:
                return {"ok": False, "message": f"edge-tts failed: {error[0]}"}
            if out.exists() and out.stat().st_size > 500:
                if strength > 0:
                    from .character import render
                    try:      # a finished WAV; the plain voice is still better than silence
                        path = render(out, self.cache_dir / "speech_jarvis.wav", strength)
                        return {"ok": True, "path": str(path), "engine": "sapi", "voice": voice, "message": "ok"}
                    except Exception as exc:
                        logging.getLogger("jarvis.voice").warning("Voice shaping failed: %s", exc)
                return {"ok": True, "path": str(out), "engine": "edge", "voice": voice, "message": "ok"}
            return {"ok": False, "message": "edge-tts produced no audio (check the internet connection)."}
        except Exception as exc:
            return {"ok": False, "message": f"edge-tts failed: {exc}"}

    def _sapi_synthesize(self, text: str, voice: str, rate: int) -> dict[str, Any]:
        if os.name != "nt":
            return {"ok": False, "message": "Windows SAPI is not available on this platform."}
        if not self.sapi_voices():
            return {"ok": False, "message": "No Windows speech voices are installed."}
        out = self.cache_dir / "speech_sapi.wav"
        text_file = self.cache_dir / "speech_input.txt"
        text_file.write_text(text, encoding="utf-8")
        volume = int(self.settings.get("voice.tts_volume", 100) or 100)
        lines = [
            "Add-Type -AssemblyName System.Speech",
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer",
        ]
        if voice:
            lines.append(f"try {{ $s.SelectVoice({_ps_quote(voice)}) }} catch {{}}")
        lines += [
            f"$s.Rate = {max(-10, min(10, rate))}",
            f"$s.Volume = {max(0, min(100, volume))}",
            f"$s.SetOutputToWaveFile({_ps_quote(str(out))})",
            f"$text = Get-Content -Raw -Encoding UTF8 {_ps_quote(str(text_file))}",
            "$s.Speak($text)",
            "$s.Dispose()",
        ]
        script_path = self.cache_dir / "speak.ps1"
        script_path.write_text("\n".join(lines), encoding="utf-8")
        try:
            result = subprocess.run(
                ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(script_path)],
                capture_output=True, text=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except Exception as exc:
            return {"ok": False, "message": f"SAPI synthesis failed: {exc}"}
        if out.exists() and out.stat().st_size > 100:
            return {"ok": True, "path": str(out), "engine": "sapi", "voice": voice, "message": "ok"}
        return {"ok": False, "message": f"SAPI synthesis failed: {(result.stderr or result.stdout or 'no output').strip()[:200]}"}
