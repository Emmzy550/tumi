import base64
import json

from tumi import audio
from tumi.audit import AuditLog
from tumi.crm import MockCRM
from tumi.dialogue import Dialogue
from tumi.gateway import CallContext, PermissionGateway, Policy
from tumi.prompts import LINES, LineBook
from tumi.session import CallSession
from tumi.speech import MockSTT, MockTTS
from tumi.telephony import twilio

from .conftest import TODAY


def test_mulaw_roundtrip_is_close():
    pcm = audio.tone(100, amplitude=8000)
    back = audio.mulaw_to_pcm16(audio.pcm16_to_mulaw(pcm))
    assert len(back) == len(pcm)
    assert abs(audio.rms(back) - audio.rms(pcm)) / audio.rms(pcm) < 0.05


def test_turn_detector_finds_utterance_end():
    det = audio.TurnDetector()
    events = []
    frames = [audio.silence(20)] * 10 + [audio.tone(20)] * 30 + [audio.silence(20)] * 40
    for f in frames:
        events += det.feed(f)
    assert [e.kind for e in events] == ["speech_start", "utterance"]
    assert len(events[1].audio) > 0


def _session(script):
    crm = MockCRM(today=TODAY, seed=1)
    gw = PermissionGateway(crm, Policy(), AuditLog(), CallContext("+260966000517"), today=TODAY)
    stt = MockSTT()
    for text in script:
        stt.push(text, 0.92)
    return CallSession(Dialogue(gw, LineBook(), "Lusaka Solar Co.", today=TODAY), stt, MockTTS())


def _speak_frames(session, ms_speech=400, ms_silence=800):
    out = []
    for _ in range(ms_speech // 20):
        out += session.feed_mulaw(audio.pcm16_to_mulaw(audio.tone(20, amplitude=9000)))
    for _ in range(ms_silence // 20):
        out += session.feed_mulaw(audio.pcm16_to_mulaw(audio.silence(20)))
    return out


def test_session_runs_dialogue_from_audio():
    s = _session(["100517"])
    greet = s.start()
    assert greet[0].kind == "audio" and greet[0].line.key == "greeting"
    s.playback_finished()
    out = _speak_frames(s)
    assert [o.line.key for o in out if o.kind == "audio"] == ["verified"]
    assert len(s.recording) > 0


def test_barge_in_clears_agent_audio():
    s = _session(["100517"])
    s.start()  # agent now speaking
    out = _speak_frames(s)
    assert out[0].kind == "clear"
    assert s.barge_ins == 1


def test_paused_session_listens_without_answering():
    heard = []
    s = _session(["hello there"])
    s.on_caller_turn = heard.append
    s.start()
    s.playback_finished()
    s.paused = True
    assert _speak_frames(s) == []
    assert heard[0].text == "hello there"


def test_twiml_and_stream_messages():
    xml = twilio.twiml_connect_stream("wss://example.test/twilio/stream", {"company": "c1"})
    assert '<Stream url="wss://example.test/twilio/stream">' in xml and 'name="company"' in xml
    start = twilio.parse_message(json.dumps({"event": "start", "start": {
        "streamSid": "MZ1", "callSid": "CA1", "customParameters": {"from": "+260966000517"}}}))
    assert start.kind == "start" and start.call_sid == "CA1" and start.params["from"] == "+260966000517"
    media = twilio.parse_message(json.dumps({"event": "media", "streamSid": "MZ1", "media": {
        "track": "inbound", "payload": base64.b64encode(b"\xff" * 160).decode()}}))
    assert media.kind == "media" and len(media.payload) == 160
    out = json.loads(twilio.media_message("MZ1", b"\x7f\x7f"))
    assert out["event"] == "media" and base64.b64decode(out["media"]["payload"]) == b"\x7f\x7f"
    assert json.loads(twilio.clear_message("MZ1")) == {"event": "clear", "streamSid": "MZ1"}


def test_twilio_signature():
    params = {"CallSid": "CA1", "From": "+260966000517"}
    sig = twilio.compute_signature("token", "https://x.test/twilio/voice", params)
    assert twilio.validate_signature("token", "https://x.test/twilio/voice", params, sig)
    assert not twilio.validate_signature("other", "https://x.test/twilio/voice", params, sig)
    assert not twilio.validate_signature("token", "https://x.test/twilio/voice", params, None)


def test_every_line_renders_with_its_placeholders():
    book = LineBook()
    for line in LINES:
        slots = {name: "X" for name in line.placeholders()}
        for lang in ("ny", "en"):
            assert book.render(line.key, lang, slots).text
