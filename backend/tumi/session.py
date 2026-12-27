"""A phone call session: audio in, turns detected, dialogue run, audio out.

Barge-in: if the caller starts speaking while Tumi is talking, the session
asks the phone adapter to clear queued audio and listens instead.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable

from . import audio
from .dialogue import AgentLine, Dialogue, TurnResult
from .speech import STT, TTS, Transcript


@dataclass
class Outbound:
    kind: str  # "audio" | "clear" | "hangup"
    line: AgentLine | None = None
    pcm16: bytes = b""


@dataclass
class CallSession:
    dialogue: Dialogue
    stt: STT
    tts: TTS
    detector: audio.TurnDetector = field(default_factory=audio.TurnDetector)
    on_caller_turn: Callable[[Transcript], None] | None = None
    on_result: Callable[[TurnResult], None] | None = None
    agent_speaking: bool = False
    barge_ins: int = 0
    paused: bool = False  # staff has taken over: keep listening, stop answering
    recording: bytearray = field(default_factory=bytearray)

    def start(self) -> list[Outbound]:
        return self._speak(self.dialogue.start())

    def playback_finished(self) -> None:
        self.agent_speaking = False

    def feed_mulaw(self, payload: bytes) -> list[Outbound]:
        pcm = audio.mulaw_to_pcm16(payload)
        self.recording.extend(pcm)
        out: list[Outbound] = []
        for event in self.detector.feed(pcm, frame_ms=max(1, len(payload) * 1000 // audio.SAMPLE_RATE)):
            if event.kind == "speech_start" and self.agent_speaking:
                self.barge_ins += 1
                self.agent_speaking = False
                out.append(Outbound("clear"))
            elif event.kind == "utterance":
                out.extend(self._caller_spoke(event.audio))
        return out

    def _caller_spoke(self, pcm16: bytes) -> list[Outbound]:
        transcript = self.stt.transcribe(pcm16)
        if self.on_caller_turn is not None:
            self.on_caller_turn(transcript)
        if self.paused:
            return []
        result = self.dialogue.handle(transcript.text, transcript.confidence)
        return self._speak(result)

    def _speak(self, result: TurnResult) -> list[Outbound]:
        if self.on_result is not None:
            self.on_result(result)
        out = []
        for line in result.lines:
            pcm = self.tts.synthesize(line.text, line.lang)
            out.append(Outbound("audio", line, pcm))
        if out:
            self.agent_speaking = True
        if result.ended:
            out.append(Outbound("hangup"))
        return out
