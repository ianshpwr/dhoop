import base64
import io

import pytest

from lib import voice


class FakeTranscribe:
    def __init__(self, statuses, transcript_uri="http://t"):
        self.statuses = list(statuses)
        self.started = None
        self.uri = transcript_uri

    def start_transcription_job(self, **kw):
        self.started = kw

    def get_transcription_job(self, TranscriptionJobName):
        s = self.statuses.pop(0)
        job = {"TranscriptionJobStatus": s, "Transcript": {"TranscriptFileUri": self.uri}}
        if s == "FAILED":
            job["FailureReason"] = "bad audio"
        return {"TranscriptionJob": job}


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.delenv("DHOOP_LOCAL", raising=False)
    monkeypatch.setattr(voice.time, "sleep", lambda s: None)


def test_media_format():
    assert voice.media_format("audio/webm") == "webm"
    assert voice.media_format("audio/webm;codecs=opus") == "webm"
    assert voice.media_format("Audio/MP4") == "mp4"
    with pytest.raises(voice.TranscribeError):
        voice.media_format("text/plain")


def test_local_mode_returns_none():
    assert voice.transcribe("b", "k", "audio/webm") is None
    assert voice.synthesize("नमस्ते") is None


def test_transcribe_success(aws, monkeypatch):
    fake = FakeTranscribe(["IN_PROGRESS", "IN_PROGRESS", "COMPLETED"])
    monkeypatch.setattr(voice, "_client", lambda n: fake)
    monkeypatch.setattr(voice, "_fetch_json", lambda u: {"results": {"transcripts": [{"transcript": " अंगीठी बंद "}]}})
    assert voice.transcribe("bkt", "audio/x.webm", "audio/webm") == "अंगीठी बंद"
    assert fake.started["MediaFormat"] == "webm" and fake.started["LanguageCode"] == "hi-IN"
    assert fake.started["Media"]["MediaFileUri"] == "s3://bkt/audio/x.webm"


def test_transcribe_failed(aws, monkeypatch):
    monkeypatch.setattr(voice, "_client", lambda n: FakeTranscribe(["FAILED"]))
    with pytest.raises(voice.TranscribeError, match="bad audio"):
        voice.transcribe("b", "k", "audio/mp4")


def test_transcribe_timeout_is_bounded(aws, monkeypatch):
    fake = FakeTranscribe(["IN_PROGRESS"] * 100)
    monkeypatch.setattr(voice, "_client", lambda n: fake)
    with pytest.raises(voice.TranscribeError, match="timed out"):
        voice.transcribe("b", "k", "audio/webm", budget_s=6)
    assert len(fake.statuses) == 100 - 4  # 6 s / 1.5 s = 4 polls


def test_transcribe_empty_and_client_error(aws, monkeypatch):
    monkeypatch.setattr(voice, "_client", lambda n: FakeTranscribe(["COMPLETED"]))
    monkeypatch.setattr(voice, "_fetch_json", lambda u: {"results": {"transcripts": [{"transcript": ""}]}})
    with pytest.raises(voice.TranscribeError):
        voice.transcribe("b", "k", "audio/webm")

    def boom(n):
        raise RuntimeError("no creds")

    monkeypatch.setattr(voice, "_client", boom)
    with pytest.raises(voice.TranscribeError):
        voice.transcribe("b", "k", "audio/webm")


def test_polly(aws, monkeypatch):
    seen = {}

    class P:
        def synthesize_speech(self, **kw):
            seen.update(kw)
            return {"AudioStream": io.BytesIO(b"mp3bytes")}

    monkeypatch.setattr(voice, "_client", lambda n: P())
    out = voice.synthesize("नमस्ते")
    assert base64.b64decode(out) == b"mp3bytes"
    assert seen["VoiceId"] == "Kajal" and seen["Engine"] == "neural"
    assert seen["LanguageCode"] == "hi-IN" and seen["OutputFormat"] == "mp3"


def test_polly_failure_returns_none(aws, monkeypatch):
    def boom(n):
        raise RuntimeError("x")

    monkeypatch.setattr(voice, "_client", boom)
    assert voice.synthesize("hi") is None
