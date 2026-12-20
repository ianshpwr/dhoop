"""Amazon Transcribe (batch, hi-IN) and Amazon Polly (Kajal, neural, hi-IN).

Local mode (DHOOP_LOCAL=1): transcribe() returns None (caller must use the transcript
the browser sent) and synthesize() returns None (no audio).
"""
import base64
import json
import os
import time
import urllib.request
import uuid

POLL_INTERVAL_S = 1.5
TRANSCRIBE_BUDGET_S = 45  # keeps transcribe + LLM + polly inside the 90 s Lambda timeout
REGION = "us-east-1"

MEDIA_FORMATS = {
    "audio/webm": "webm", "video/webm": "webm",
    "audio/mp4": "mp4", "audio/x-m4a": "mp4", "audio/m4a": "mp4", "video/mp4": "mp4",
    "audio/mpeg": "mp3", "audio/mp3": "mp3",
    "audio/wav": "wav", "audio/x-wav": "wav", "audio/wave": "wav",
    "audio/ogg": "ogg", "audio/flac": "flac", "audio/amr": "amr",
}


class TranscribeError(Exception):
    pass


def is_local():
    return os.environ.get("DHOOP_LOCAL") == "1"


def media_format(content_type):
    """'audio/webm;codecs=opus' -> 'webm'. Raises TranscribeError if unsupported."""
    base = (content_type or "").split(";")[0].strip().lower()
    fmt = MEDIA_FORMATS.get(base)
    if not fmt:
        raise TranscribeError("unsupported audio type: %r" % content_type)
    return fmt


def _client(name):
    import boto3
    return boto3.client(name, region_name=os.environ.get("AWS_REGION", REGION))


def _fetch_json(url):
    with urllib.request.urlopen(url, timeout=15) as r:
        return json.loads(r.read().decode("utf-8"), strict=False)


def transcribe(bucket, key, content_type, budget_s=TRANSCRIBE_BUDGET_S):
    """Return the transcript text, or None in local mode. Raises TranscribeError on failure."""
    if is_local():
        return None
    fmt = media_format(content_type)
    name = "dhoop-" + uuid.uuid4().hex
    try:
        tr = _client("transcribe")
        tr.start_transcription_job(
            TranscriptionJobName=name,
            LanguageCode="hi-IN",
            MediaFormat=fmt,
            Media={"MediaFileUri": "s3://%s/%s" % (bucket, key)},
        )
        for _ in range(max(1, int(budget_s / POLL_INTERVAL_S))):
            time.sleep(POLL_INTERVAL_S)
            job = tr.get_transcription_job(TranscriptionJobName=name)["TranscriptionJob"]
            status = job["TranscriptionJobStatus"]
            if status == "COMPLETED":
                data = _fetch_json(job["Transcript"]["TranscriptFileUri"])
                text = data["results"]["transcripts"][0]["transcript"].strip()
                if not text:
                    raise TranscribeError("empty transcript")
                return text
            if status == "FAILED":
                raise TranscribeError("transcribe job failed: %s" % job.get("FailureReason", "unknown"))
    except TranscribeError:
        raise
    except Exception as e:  # boto errors, network, bad shapes
        raise TranscribeError("transcribe error: %s" % type(e).__name__)
    raise TranscribeError("transcribe timed out")


def synthesize(text):
    """Return base64 mp3 of `text` spoken by Kajal, or None (local mode / failure)."""
    if is_local() or not text:
        return None
    try:
        resp = _client("polly").synthesize_speech(
            Text=text[:2900], OutputFormat="mp3", VoiceId="Kajal",
            Engine="neural", LanguageCode="hi-IN")
        return base64.b64encode(resp["AudioStream"].read()).decode("ascii")
    except Exception:
        return None
