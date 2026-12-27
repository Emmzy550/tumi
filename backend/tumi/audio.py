"""Audio helpers: G.711 mu-law, energy, turn detection and barge-in.

Phone audio arrives as 8 kHz mu-law in 20 ms frames (160 bytes). Python
3.13 removed `audioop`, so the codec is implemented here with lookup tables.
"""

from __future__ import annotations

import io
import math
import struct
import wave
from dataclasses import dataclass, field

SAMPLE_RATE = 8000
FRAME_MS = 20
FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000  # mu-law: one byte per sample

_BIAS = 0x84
_CLIP = 32635


def _decode_byte(u: int) -> int:
    u = ~u & 0xFF
    sign = u & 0x80
    exponent = (u >> 4) & 0x07
    mantissa = u & 0x0F
    sample = ((mantissa << 3) + _BIAS) << exponent
    sample -= _BIAS
    return -sample if sign else sample


def _encode_sample(sample: int) -> int:
    sign = 0x80 if sample < 0 else 0
    if sample < 0:
        sample = -sample
    sample = min(sample, _CLIP) + _BIAS
    exponent = 7
    mask = 0x4000
    while exponent > 0 and not (sample & mask):
        exponent -= 1
        mask >>= 1
    mantissa = (sample >> (exponent + 3)) & 0x0F
    return ~(sign | (exponent << 4) | mantissa) & 0xFF


_DECODE = [_decode_byte(i) for i in range(256)]
_ENCODE = bytes(_encode_sample(s - 32768) for s in range(65536))


def mulaw_to_pcm16(data: bytes) -> bytes:
    return struct.pack(f"<{len(data)}h", *(_DECODE[b] for b in data))


def pcm16_to_mulaw(data: bytes) -> bytes:
    samples = struct.unpack(f"<{len(data) // 2}h", data[: len(data) // 2 * 2])
    return bytes(_ENCODE[s + 32768] for s in samples)


def rms(pcm16: bytes) -> float:
    n = len(pcm16) // 2
    if n == 0:
        return 0.0
    samples = struct.unpack(f"<{n}h", pcm16[: n * 2])
    return math.sqrt(sum(s * s for s in samples) / n)


def tone(ms: int, freq: float = 220.0, amplitude: int = 6000, rate: int = SAMPLE_RATE) -> bytes:
    n = rate * ms // 1000
    return struct.pack(f"<{n}h", *(int(amplitude * math.sin(2 * math.pi * freq * i / rate)) for i in range(n)))


def silence(ms: int, rate: int = SAMPLE_RATE) -> bytes:
    return b"\x00\x00" * (rate * ms // 1000)


def wav_bytes(pcm16: bytes, rate: int = SAMPLE_RATE) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm16)
    return buf.getvalue()


@dataclass
class TurnDetectorConfig:
    speech_threshold: float = 500.0     # RMS above the noise floor that counts as speech
    min_speech_ms: int = 120            # speech needed before an utterance starts
    end_silence_ms: int = 700           # silence that ends the caller's turn
    max_utterance_ms: int = 15000


@dataclass
class TurnEvent:
    kind: str  # "speech_start" | "utterance"
    audio: bytes = b""


@dataclass
class TurnDetector:
    """Energy-based end-of-turn detection on 16-bit PCM frames."""

    config: TurnDetectorConfig = field(default_factory=TurnDetectorConfig)
    noise_floor: float = 100.0
    _speech_ms: int = 0
    _silence_ms: int = 0
    _in_utterance: bool = False
    _buffer: bytearray = field(default_factory=bytearray)

    def feed(self, frame: bytes, frame_ms: int = FRAME_MS) -> list[TurnEvent]:
        events: list[TurnEvent] = []
        level = rms(frame)
        is_speech = level > self.noise_floor + self.config.speech_threshold
        if not is_speech and not self._in_utterance:
            # Track background noise slowly while nobody is talking.
            self.noise_floor = 0.95 * self.noise_floor + 0.05 * level

        if self._in_utterance:
            self._buffer.extend(frame)
            if is_speech:
                self._silence_ms = 0
            else:
                self._silence_ms += frame_ms
            total_ms = len(self._buffer) // 2 * 1000 // SAMPLE_RATE
            if self._silence_ms >= self.config.end_silence_ms or total_ms >= self.config.max_utterance_ms:
                events.append(TurnEvent("utterance", bytes(self._buffer)))
                self._reset()
            return events

        if is_speech:
            self._speech_ms += frame_ms
            self._buffer.extend(frame)
            if self._speech_ms >= self.config.min_speech_ms:
                self._in_utterance = True
                self._silence_ms = 0
                events.append(TurnEvent("speech_start"))
        else:
            self._speech_ms = 0
            self._buffer.clear()
        return events

    def _reset(self) -> None:
        self._in_utterance = False
        self._speech_ms = 0
        self._silence_ms = 0
        self._buffer = bytearray()
