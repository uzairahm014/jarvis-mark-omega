"""The JARVIS sound: a calm British neural voice, shaped to sound like a machine intelligence in a room.

These are stock synthetic voices, not a copy of any actor. The shaping is ours: a cleaner low end, clearer
consonants, a faint metallic double, a short room, and even loudness.
"""
from __future__ import annotations

import wave
from pathlib import Path

import numpy as np

# name -> (neural voice, pitch, rate in percent, strength of the machine character)
VOICES: dict[str, tuple[str, str, int, float]] = {
    "jarvis": ("en-GB-RyanNeural", "-7Hz", 2, 1.0),
    "butler": ("en-GB-ThomasNeural", "-4Hz", 0, 0.7),
    "modern": ("en-GB-OliverNeural", "-5Hz", 4, 0.8),
    "natural": ("en-GB-RyanNeural", "+0Hz", 0, 0.0),
}
DEFAULT = "jarvis"


def shape(audio: np.ndarray, rate: int, strength: float = 1.0) -> np.ndarray:
    """Apply the character to mono float audio in -1..1."""
    x = np.asarray(audio, dtype=np.float64)
    if x.size == 0 or strength <= 0:
        return x
    # silence on both sides: the filter spreads slightly backwards, and the room needs space to fade
    lead = int(rate * 0.12)
    x = np.concatenate([np.zeros(lead), x, np.zeros(int(rate * 0.35))])
    f = np.fft.rfftfreq(x.size, 1 / rate)
    bump = lambda centre, width, db: db * np.exp(-0.5 * (np.log2(np.maximum(f, 1) / centre) / width) ** 2)
    curve = bump(150, 0.7, 1.5) + bump(420, 0.6, -2.5) + bump(3200, 0.7, 3.5) + bump(7500, 0.6, 1.5)
    gain = 10 ** (curve * strength / 20) / np.sqrt(1 + (75 / np.maximum(f, 1)) ** 6)
    dry = np.fft.irfft(np.fft.rfft(x) * gain, x.size)

    def echo(ms: float) -> np.ndarray:
        d = int(rate * ms / 1000)
        return np.concatenate([np.zeros(d), dry[:-d]])

    # the metallic double: a very short copy that drifts slightly, so it never rings on one note
    t = np.arange(dry.size)
    drift = t - rate * (0.0065 + 0.0012 * np.sin(2 * np.pi * 0.6 * t / rate))
    double = np.interp(drift, t, dry, left=0.0)
    room = sum(g * echo(ms) for ms, g in ((19, .085), (31, -.065), (47, .055), (71, -.040), (103, .028), (149, .018)))
    wet = dry + strength * (0.20 * double + room)

    # even loudness: quiet words come up, loud ones stay
    size = max(1, int(rate * 0.03))
    level = np.sqrt(np.convolve(wet ** 2, np.ones(size) / size, "same")) + 1e-4
    target = np.percentile(level, 90)
    wet *= np.clip((target / level) ** (0.28 * strength), 0.5, 2.0)
    wet = wet[int(lead * 0.8):-int(rate * 0.1)]
    edge = min(int(rate * 0.02), wet.size // 2)
    fade = np.sin(np.linspace(0, np.pi / 2, edge)) ** 2
    wet[:edge] *= fade
    wet[-edge:] *= fade[::-1]
    peak = float(np.max(np.abs(wet))) or 1.0
    return np.tanh(wet / peak * 1.25) / np.tanh(1.25) * 0.92


def decode(path: str | Path) -> tuple[np.ndarray, int]:
    """Read compressed speech as mono float samples."""
    import av
    parts = []
    with av.open(str(path)) as media:
        stream = media.streams.audio[0]
        rate = stream.rate
        convert = av.AudioResampler(format="flt", layout="mono", rate=rate)
        for frame in media.decode(stream):
            parts += [out.to_ndarray().reshape(-1) for out in convert.resample(frame)]
        parts += [out.to_ndarray().reshape(-1) for out in convert.resample(None)]
    return (np.concatenate(parts) if parts else np.zeros(0, np.float32)), int(rate)


def render(source: str | Path, target: str | Path, strength: float) -> Path:
    """Turn a synthesised MP3 into the finished JARVIS WAV."""
    audio, rate = decode(source)
    pcm = (np.clip(shape(audio, rate, strength), -1, 1) * 32767).astype("<i2")
    with wave.open(str(target), "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm.tobytes())
    return Path(target)
