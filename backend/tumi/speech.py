"""Speech-to-text and text-to-speech adapters.

Mock adapters run with no cloud account. Google adapters load the client
libraries lazily and report "Not connected" when the library or credentials
are missing. Credentials are read on the server only.
"""

from __future__ import annotations

import os
from collections import deque
from dataclasses import dataclass
from typing import Protocol

from . import audio


@dataclass
class Transcript:
    text: str
    confidence: float | None
    language: str | None = None


class SpeechNotConnected(Exception):
    pass


class STT(Protocol):
    name: str
    is_mock: bool

    def transcribe(self, pcm16: bytes, sample_rate: int = audio.SAMPLE_RATE) -> Transcript: ...


class TTS(Protocol):
    name: str
    is_mock: bool

    def synthesize(self, text: str, lang: str) -> bytes: ...


class MockSTT:
    """Returns scripted transcripts in order. Used by tests and Mock phone calls."""

    name = "mock"
    is_mock = True

    def __init__(self, script: list[Transcript] | None = None):
        self._script: deque[Transcript] = deque(script or [])

    def push(self, text: str, confidence: float = 0.9) -> None:
        self._script.append(Transcript(text, confidence))

    def transcribe(self, pcm16: bytes, sample_rate: int = audio.SAMPLE_RATE) -> Transcript:
        if self._script:
            return self._script.popleft()
        return Transcript("", 0.0)


class MockTTS:
    """Produces a soft tone whose length follows the text, so timing is realistic."""

    name = "mock"
    is_mock = True

    def synthesize(self, text: str, lang: str) -> bytes:
        words = max(1, len(text.split()))
        return audio.tone(min(8000, words * 60), amplitude=2000)


# Google Cloud language codes. Google's support for Zambian languages is
# limited; set these to the best available model for your account.
def _google_stt_language() -> str:
    return os.environ.get("TUMI_STT_LANGUAGE", "en-ZA")


def _google_stt_alternatives() -> list[str]:
    raw = os.environ.get("TUMI_STT_ALT_LANGUAGES", "")
    return [code.strip() for code in raw.split(",") if code.strip()]


class GoogleSTT:
    name = "google"
    is_mock = False

    def __init__(self) -> None:
        try:
            from google.cloud import speech  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover - depends on optional package
            raise SpeechNotConnected("Install google-cloud-speech on the server.") from exc
        if not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            raise SpeechNotConnected("Set GOOGLE_APPLICATION_CREDENTIALS on the server.")
        self._speech = speech
        self._client = speech.SpeechClient()

    def transcribe(self, pcm16: bytes, sample_rate: int = audio.SAMPLE_RATE) -> Transcript:  # pragma: no cover
        speech = self._speech
        config = speech.RecognitionConfig(
            encoding=speech.RecognitionConfig.AudioEncoding.LINEAR16,
            sample_rate_hertz=sample_rate,
            language_code=_google_stt_language(),
            alternative_language_codes=_google_stt_alternatives(),
            model="phone_call",
            enable_automatic_punctuation=True,
        )
        response = self._client.recognize(config=config, audio=speech.RecognitionAudio(content=pcm16))
        if not response.results:
            return Transcript("", 0.0)
        best = response.results[0].alternatives[0]
        return Transcript(best.transcript, float(best.confidence or 0.0), response.results[0].language_code or None)


class GoogleTTS:
    name = "google"
    is_mock = False

    def __init__(self) -> None:
        try:
            from google.cloud import texttospeech  # type: ignore[import-not-found]
        except ImportError as exc:  # pragma: no cover
            raise SpeechNotConnected("Install google-cloud-texttospeech on the server.") from exc
        if not os.environ.get("GOOGLE_APPLICATION_CREDENTIALS"):
            raise SpeechNotConnected("Set GOOGLE_APPLICATION_CREDENTIALS on the server.")
        self._tts = texttospeech
        self._client = texttospeech.TextToSpeechClient()

    def synthesize(self, text: str, lang: str) -> bytes:  # pragma: no cover
        tts = self._tts
        voice = tts.VoiceSelectionParams(
            language_code=os.environ.get("TUMI_TTS_LANGUAGE", "en-ZA"),
            name=os.environ.get("TUMI_TTS_VOICE") or None,
        )
        cfg = tts.AudioConfig(audio_encoding=tts.AudioEncoding.LINEAR16, sample_rate_hertz=audio.SAMPLE_RATE)
        out = self._client.synthesize_speech(input=tts.SynthesisInput(text=text), voice=voice, audio_config=cfg)
        # LINEAR16 responses carry a 44-byte WAV header.
        return out.audio_content[44:]


def make_speech(mode: str) -> tuple[STT, TTS]:
    if mode == "live":
        return GoogleSTT(), GoogleTTS()
    return MockSTT(), MockTTS()
