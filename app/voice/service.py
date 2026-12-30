"""VoiceService: ties capture, recognition, wake word, TTS and playback together."""
from __future__ import annotations

import datetime
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from PySide6.QtCore import QObject, Signal

from ..core.events import STATE_CHANGED, TRANSCRIPT, ACTIVITY, bus
from .audio_engine import AudioEngine, SpeechPlayer
from .speech_recognition import SpeechRecognizer
from .speech_synthesis import SpeechSynthesizer
from .wakeword import WakeWordMatcher


def clean_for_speech(text: str) -> str:
    text = re.sub(r"```.*?```", " code block. ", text, flags=re.S)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"[*_`#>]+", "", text)
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.M)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) > 900:
        cut = text[:900]
        end = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
        text = cut[: end + 1] if end > 200 else cut + "..."
    return text


class VoiceService(QObject):
    _transcribed = Signal(str, str)     # text, backend/error marker
    _transcribe_failed = Signal(str)
    _tts_ready = Signal(int, str, str)  # generation, path, engine
    _tts_failed = Signal(int, str)
    _asr_status = Signal(str)

    def __init__(self, settings, permissions, router, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.permissions = permissions
        self.router = router
        self.engine = AudioEngine(settings, permissions, self)
        self.player = SpeechPlayer(settings, self)
        self.recognizer = SpeechRecognizer(settings, router)
        self.synth = SpeechSynthesizer(settings, settings.home)
        self.wake = WakeWordMatcher(settings.get("voice.wake_word", "jarvis"))
        self.executor = ThreadPoolExecutor(max_workers=2, thread_name_prefix="voice")
        self.on_text: Callable[[str, str], None] | None = None
        self.mode = "off"              # off | wake | ptt
        self.listening = False         # assistant is currently thinking/executing
        self._followup_until = 0.0
        self._busy_asr = False
        self._speak_generation = 0
        self._ptt_active = False
        self._interrupted = False
        self._last_activity = 0.0

        self.engine.utterance.connect(self._on_utterance)
        self.engine.speech_started.connect(self._on_speech_started)
        self.engine.level.connect(self._on_input_level)
        self.player.finished.connect(self._on_playback_finished)
        self.player.started.connect(self._on_playback_started)
        self.player.level.connect(self._on_output_level)
        self.player.error.connect(lambda msg: bus.emit(ACTIVITY, f"Audio error: {msg}"))
        self._transcribed.connect(self._handle_transcript)
        self._transcribe_failed.connect(self._handle_asr_failure)
        self._tts_ready.connect(self._play_synthesized)
        self._tts_failed.connect(self._handle_tts_failure)

    # -- lifecycle ---------------------------------------------------
    def start(self, mode: str | None = None) -> tuple[bool, str]:
        ok = self.engine.start()
        if not ok:
            return False, self.engine.error or "Could not start the microphone."
        self.mode = mode or ("wake" if self.settings.get("voice.wake_enabled", False) else "ptt")
        self.settings.set("voice.enabled", True)
        return True, f"Microphone ready: {self.engine.device_name}. Mode: {self.mode}."

    def stop(self) -> None:
        self.stop_speaking()
        self.engine.stop()
        self.mode = "off"
        self.settings.set("voice.enabled", False)
        bus.emit(STATE_CHANGED, "idle")

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        if mode == "wake":
            self.settings.set("voice.wake_enabled", True)
        elif mode == "ptt":
            self.settings.set("voice.wake_enabled", False)

    def set_busy(self, busy: bool) -> None:
        self.listening = busy
        if busy:
            self._followup_until = 0.0

    def open_followup(self, seconds: float) -> None:
        """Accept the next sentence without the wake word, for example a yes or no."""
        self._followup_until = time.time() + seconds

    # -- push to talk ------------------------------------------------
    def ptt_down(self) -> None:
        self._ptt_active = True
        if not self.engine.capturing:
            ok, msg = self.start("ptt")
            if not ok:
                bus.emit(ACTIVITY, msg)
                self._ptt_active = False
                return
        if self.player.playing:
            self.stop_speaking()
        self._interrupted = False
        bus.emit(STATE_CHANGED, "listening")

    def ptt_up(self) -> None:
        if not self._ptt_active:
            return
        self._ptt_active = False
        self.engine.flush_ptt()
        if not self.engine.capturing:
            self.mode = "off"

    # -- capture handlers --------------------------------------------
    def _on_input_level(self, level: float) -> None:
        if not self.player.playing and not self.listening:
            bus.emit("audio.level", {"source": "input", "level": level})

    def _on_output_level(self, level: float) -> None:
        bus.emit("audio.level", {"source": "output", "level": level})

    def _on_speech_started(self) -> None:
        now = time.time()
        self._last_activity = now
        if self.player.playing and self.settings.get("voice.barge_in", True) and not self.listening:
            self._interrupted = True
            self.stop_speaking()
            bus.emit(ACTIVITY, "Interrupted.")
            bus.emit(STATE_CHANGED, "listening")

    def _on_utterance(self, pcm: bytes, sample_rate: int) -> None:
        if self.player.playing and not self._interrupted:
            return
        if self.listening:
            # The assistant is busy. Only accept speech in push-to-talk or wake mode
            # as a potential interruption when it explicitly becomes idle. Drop here.
            return
        if self._ptt_active and time.time() - self._last_activity > 60:
            return
        if self._busy_asr:
            return
        self._busy_asr = True
        self.executor.submit(self._transcribe_job, pcm, sample_rate)

    def _transcribe_job(self, pcm: bytes, sample_rate: int) -> None:
        try:
            result = self.recognizer.transcribe(pcm, sample_rate)
        except Exception as exc:
            result = {"ok": False, "text": "", "error": str(exc)}
        self._busy_asr = False
        if result.get("ok"):
            text = (result.get("text") or "").strip()
            if text:
                self._transcribed.emit(text, result.get("backend", ""))
        else:
            self._transcribe_failed.emit(result.get("error", "Transcription failed."))

    def _handle_asr_failure(self, error: str) -> None:
        now = time.time()
        if now - getattr(self, "_last_asr_error_at", 0) > 30:
            self._last_asr_error_at = now
            bus.emit(ACTIVITY, error)
        bus.emit(STATE_CHANGED, "idle" if not self.listening else "thinking")

    def _handle_transcript(self, text: str, backend: str) -> None:
        now = time.time()
        in_followup = now < self._followup_until
        command = ""
        if self.mode == "wake" and not in_followup and not self._ptt_active:
            detected, rest = self.wake.match(text)
            if not detected:
                return
            bus.emit(TRANSCRIPT, {"text": text, "wake": True, "command": rest})
            command = rest
            if not command:
                self._followup_until = now + float(self.settings.get("voice.followup_seconds", 8))
                self._speak_and_wait("Yes, sir?")
                return
        else:
            command = text
            bus.emit(TRANSCRIPT, {"text": text, "wake": in_followup, "command": text})
        if not command.strip():
            return
        self._followup_until = 0.0
        self._interrupted = False
        bus.emit(STATE_CHANGED, "thinking")
        if self.on_text:
            self.on_text(command.strip(), "voice")

    # -- speech output -----------------------------------------------
    def in_quiet_hours(self) -> bool:
        cfg = self.settings.get("app.quiet_hours", {}) or {}
        if not cfg.get("enabled"):
            return False
        try:
            start = datetime.datetime.strptime(cfg.get("start", "22:00"), "%H:%M").time()
            end = datetime.datetime.strptime(cfg.get("end", "07:00"), "%H:%M").time()
        except Exception:
            return False
        now = datetime.datetime.now().time()
        if start <= end:
            return start <= now <= end
        return now >= start or now <= end

    def speak(self, text: str, urgent: bool = False) -> bool:
        """Speak text asynchronously. Returns False if skipped (quiet hours/empty)."""
        cleaned = clean_for_speech(text)
        if not cleaned:
            return False
        if not urgent and self.in_quiet_hours():
            bus.emit(ACTIVITY, "Quiet hours: speech skipped.")
            return False
        if not self.settings.get("voice.enabled", False):
            return False
        self.stop_speaking()
        self._speak_generation += 1
        generation = self._speak_generation
        engine = self.settings.get("voice.tts_backend", "auto")
        voice = self.settings.get("voice.tts_voice", "")
        self.executor.submit(self._synth_job, generation, cleaned, engine, voice)
        return True

    def _synth_job(self, generation: int, text: str, engine: str, voice: str) -> None:
        try:
            result = self.synth.synthesize(text, engine, voice)
        except Exception as exc:
            result = {"ok": False, "message": str(exc)}
        if generation != self._speak_generation:
            return
        if result.get("ok"):
            self._tts_ready.emit(generation, result["path"], result.get("engine", "sapi"))
        else:
            self._tts_failed.emit(generation, result.get("message", "Speech synthesis failed."))

    def _play_synthesized(self, generation: int, path: str, engine: str) -> None:
        if generation != self._speak_generation:
            return
        if not self.engine.capturing and not self.settings.get("voice.enabled", False):
            return
        volume = int(self.settings.get("voice.tts_volume", 100) or 100)
        self.engine.set_speaking(True)
        if engine == "sapi":
            ok = self.player.play_wav(path, volume)
        else:
            ok = self.player.play_media(path, volume)
        if not ok:
            self.engine.set_speaking(False)
            bus.emit(STATE_CHANGED, "idle")

    def _handle_tts_failure(self, generation: int, message: str) -> None:
        if generation != self._speak_generation:
            return
        bus.emit(ACTIVITY, f"Speech output unavailable: {message}")
        bus.emit(STATE_CHANGED, "idle")

    def _on_playback_started(self) -> None:
        self._interrupted = False
        bus.emit(STATE_CHANGED, "speaking")

    def _on_playback_finished(self) -> None:
        self.engine.set_speaking(False)
        if not self.listening:
            bus.emit(STATE_CHANGED, "idle")

    def _speak_and_wait(self, text: str) -> None:
        self.speak(text)

    def stop_speaking(self) -> None:
        self._speak_generation += 1
        self.player.stop()

    def shutdown(self) -> None:
        self.stop_speaking()
        self.engine.stop()
        self.executor.shutdown(wait=False, cancel_futures=True)
