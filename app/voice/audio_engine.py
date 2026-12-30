"""Microphone capture with energy-based VAD, and speech playback.

Audio capture uses QtMultimedia (QAudioSource) at 16 kHz mono int16.
Speech playback uses QAudioSink for PCM WAV (SAPI output) and
QMediaPlayer for compressed audio (edge-tts MP3).
"""
from __future__ import annotations

import math
import time
import wave
from array import array
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer, QUrl, Signal
from PySide6.QtMultimedia import QAudio, QAudioFormat, QAudioSink, QAudioSource, QMediaDevices, QMediaPlayer, QAudioOutput


def list_input_devices() -> list[str]:
    try:
        return [d.description() for d in QMediaDevices.audioInputs()]
    except Exception:
        return []


def list_output_devices() -> list[str]:
    try:
        return [d.description() for d in QMediaDevices.audioOutputs()]
    except Exception:
        return []


class AudioEngine(QObject):
    """Continuous microphone capture. Emits complete utterances after silence."""

    utterance = Signal(bytes, int)       # pcm16 mono, sample rate
    level = Signal(float)                # 0..1 input level
    speech_started = Signal()

    SAMPLE_RATE = 16000
    FRAME_BYTES = 960                    # 30 ms

    def __init__(self, settings, permissions=None, parent=None):
        super().__init__(parent)
        self.settings = settings
        self.permissions = permissions
        self._source: QAudioSource | None = None
        self._io = None
        self._capturing = False
        self._speaking = False
        self._buffer = bytearray()
        self._preroll = bytearray()
        self._in_speech = False
        self._silence_ms = 0
        self._utterance_ms = 0
        self.device_name = ""
        self.error = ""

    # -- capture control ---------------------------------------------
    def start(self) -> bool:
        if self._capturing:
            return True
        if self.permissions is not None:
            try:
                self.permissions.check("microphone", "Use microphone", "start voice capture")
            except Exception as exc:
                self.error = str(exc)
                return False
        fmt = QAudioFormat()
        fmt.setSampleRate(self.SAMPLE_RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        wanted = self.settings.get("voice.input_device", "")
        device = None
        for candidate in QMediaDevices.audioInputs():
            if wanted and wanted.lower() in candidate.description().lower():
                device = candidate
                break
        if device is None:
            device = QMediaDevices.defaultAudioInput()
        if device is None or device.isNull():
            self.error = "No microphone found."
            return False
        if not device.isFormatSupported(fmt):
            self.error = f"Microphone '{device.description()}' does not support 16 kHz mono audio."
            try:
                fmt = device.preferredFormat()
                fmt.setChannelCount(1)
                fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            except Exception:
                pass
        self.device_name = device.description()
        self._source = QAudioSource(device, fmt, self)
        self._source.setBufferSize(self.SAMPLE_RATE * 2)
        self._io = self._source.start()
        if self._io is None:
            self.error = "Could not open the microphone."
            self._source = None
            return False
        self._io.readyRead.connect(self._on_ready_read)
        self._capturing = True
        self.error = ""
        return True

    def stop(self) -> None:
        if not self._capturing:
            return
        try:
            if self._source is not None:
                self._source.stop()
                self._source.deleteLater()
        except Exception:
            pass
        self._source = None
        self._io = None
        self._capturing = False
        self._reset_utterance()

    @property
    def capturing(self) -> bool:
        return self._capturing

    def set_speaking(self, speaking: bool) -> None:
        self._speaking = speaking
        if speaking:
            self._reset_utterance()

    def _reset_utterance(self) -> None:
        self._buffer = bytearray()
        self._preroll = bytearray()
        self._in_speech = False
        self._silence_ms = 0
        self._utterance_ms = 0

    # -- VAD ---------------------------------------------------------
    def _on_ready_read(self) -> None:
        if self._io is None:
            return
        data = bytes(self._io.readAll())
        if not data:
            return
        self._buffer.extend(data)
        threshold = float(self.settings.get("voice.vad_threshold", 0.015))
        silence_limit = int(self.settings.get("voice.silence_ms", 900))
        while len(self._buffer) >= self.FRAME_BYTES:
            frame = bytes(self._buffer[:self.FRAME_BYTES])
            del self._buffer[:self.FRAME_BYTES]
            samples = array("h")
            samples.frombytes(frame)
            if not samples:
                continue
            rms = math.sqrt(sum(s * s for s in samples) / len(samples)) / 32768.0
            level = min(1.0, rms * 12.0)
            self.level.emit(level)
            if rms >= threshold:
                if not self._in_speech:
                    self._in_speech = True
                    self._silence_ms = 0
                    self._buffer_pre = bytearray(self._preroll)
                    self._preroll = bytearray()
                    self._collected = bytearray()
                    if not self._speaking:
                        self.speech_started.emit()
                self._silence_ms = 0
                self._collected.extend(frame)
                self._utterance_ms += 30
                if self._utterance_ms >= 15000:
                    self._finish_utterance()
            else:
                max_preroll = self.SAMPLE_RATE * 2 * 300 // 1000
                self._preroll.extend(frame)
                if len(self._preroll) > max_preroll:
                    del self._preroll[: len(self._preroll) - max_preroll]
                if self._in_speech:
                    self._collected.extend(frame)
                    self._silence_ms += 30
                    self._utterance_ms += 30
                    if self._silence_ms >= silence_limit:
                        self._finish_utterance()

    def _finish_utterance(self) -> None:
        pcm = bytes(getattr(self, "_buffer_pre", b"")) + bytes(getattr(self, "_collected", b""))
        self._in_speech = False
        self._silence_ms = 0
        self._utterance_ms = 0
        self._collected = bytearray()
        if len(pcm) >= int(self.SAMPLE_RATE * 2 * 0.3):
            self.utterance.emit(pcm, self.SAMPLE_RATE)

    def flush_ptt(self) -> None:
        """Force the current speech buffer out (push-to-talk release)."""
        if self._in_speech:
            self._finish_utterance()


class SpeechPlayer(QObject):
    """Plays synthesized speech. Supports stop() for barge-in."""

    started = Signal()
    finished = Signal()
    level = Signal(float)
    error = Signal(str)

    def __init__(self, settings, parent=None):
        super().__init__(parent)
        self.settings = settings
        self._sink: QAudioSink | None = None
        self._sink_io = None
        self._sink_buffer = None
        self._envelope: list[float] = []
        self._play_started = 0.0
        self._duration = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(50)
        self._timer.timeout.connect(self._emit_level)
        self._player = QMediaPlayer(self)
        self._output = QAudioOutput(self)
        self._player.setAudioOutput(self._output)
        self._player.playbackStateChanged.connect(self._on_media_state)
        self._playing = False
        self._mode = ""
        self._finish_emitted = True

    @property
    def playing(self) -> bool:
        return self._playing

    def play_wav(self, wav_path: str, volume_percent: int = 100) -> bool:
        """Play a 16-bit PCM WAV file through QAudioSink with envelope tracking."""
        self.stop()
        try:
            with wave.open(wav_path, "rb") as handle:
                channels = handle.getnchannels()
                width = handle.getsampwidth()
                rate = handle.getframerate()
                raw = handle.readframes(handle.getnframes())
            if width != 2:
                return self._play_media(wav_path, volume_percent)
            mono = array("h")
            mono.frombytes(raw)
            if channels > 1:
                mono = array("h", mono[::channels])
            samples_per_ms = max(1, rate // 1000)
            window = samples_per_ms * 50
            self._envelope = []
            peak = 1.0
            for start in range(0, len(mono), window):
                chunk = mono[start:start + window]
                if not chunk:
                    break
                rms = math.sqrt(sum(s * s for s in chunk) / len(chunk))
                self._envelope.append(rms)
                peak = max(peak, rms)
            self._envelope = [min(1.0, v / (peak * 0.9 or 1.0)) for v in self._envelope]
            self._duration = len(mono) / float(rate)
            fmt = QAudioFormat()
            fmt.setSampleRate(rate)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            device = QMediaDevices.defaultAudioOutput()
            wanted = self.settings.get("voice.output_device", "")
            for candidate in QMediaDevices.audioOutputs():
                if wanted and wanted.lower() in candidate.description().lower():
                    device = candidate
                    break
            if device is None or device.isNull():
                self.error.emit("No audio output device.")
                return False
            self._sink = QAudioSink(device, fmt, self)
            self._sink.setVolume(max(0.0, min(1.0, volume_percent / 100.0)))
            self._sink_buffer = QBuffer(self)
            self._sink_buffer.setData(QByteArray(raw))
            self._sink_buffer.open(QIODevice.OpenModeFlag.ReadOnly)
            self._sink.start(self._sink_buffer)
            self._mode = "wav"
            self._playing = True
            self._finish_emitted = False
            self._play_started = time.time()
            self._timer.start()
            self.started.emit()
            return True
        except Exception as exc:
            self.error.emit(f"WAV playback failed: {exc}")
            return False

    def _play_media(self, path: str, volume_percent: int) -> bool:
        self._mode = "media"
        self._player.setSource(QUrl.fromLocalFile(path))
        self._output.setVolume(max(0.0, min(1.0, volume_percent / 100.0)))
        self._player.play()
        self._playing = True
        self._finish_emitted = False
        self.started.emit()
        return True

    def play_media(self, path: str, volume_percent: int = 100) -> bool:
        self.stop()
        return self._play_media(path, volume_percent)

    def _emit_level(self) -> None:
        if not self._playing:
            return
        if self._mode == "wav":
            elapsed = time.time() - self._play_started
            index = int(elapsed / 0.05)
            if index < len(self._envelope):
                self.level.emit(self._envelope[index] * 0.8)
            if elapsed >= self._duration - 0.03 or (self._sink is not None and self._sink.state() == QAudio.State.IdleState and self._sink_buffer is not None and self._sink_buffer.atEnd()):
                self._finish()
        elif self._mode == "media":
            if self._player.playbackState() in (QMediaPlayer.PlaybackState.StoppedState,):
                self._finish()

    def _on_media_state(self, state) -> None:
        if self._mode == "media" and self._playing and state == QMediaPlayer.PlaybackState.StoppedState:
            self._finish()

    def _finish(self) -> None:
        if self._finish_emitted:
            return
        self._finish_emitted = True
        self._playing = False
        self._timer.stop()
        self._cleanup()
        self.level.emit(0.0)
        self.finished.emit()

    def stop(self) -> None:
        was_playing = self._playing
        self._playing = False
        self._finish_emitted = True
        self._timer.stop()
        if self._mode == "media":
            try:
                self._player.stop()
            except Exception:
                pass
        self._cleanup()
        if was_playing:
            self.level.emit(0.0)
            self.finished.emit()

    def _cleanup(self) -> None:
        if self._sink is not None:
            try:
                self._sink.stop()
                self._sink.deleteLater()
            except Exception:
                pass
            self._sink = None
        if self._sink_buffer is not None:
            try:
                self._sink_buffer.close()
                self._sink_buffer.deleteLater()
            except Exception:
                pass
            self._sink_buffer = None

    def set_volume(self, percent: int) -> None:
        if self._output is not None:
            self._output.setVolume(max(0.0, min(1.0, percent / 100.0)))
