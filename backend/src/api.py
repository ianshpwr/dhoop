"""Single Lambda Function URL router (PRD section 13).

CORS is NOT handled here: it lives only in the Function URL config (template.yaml).
Adding headers in code would duplicate them and break browsers.
"""
import base64
import json
import os
import re
import uuid

import jobs
from lib import ai, alerts, clock, risk, store, voice, weather

ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,39}$")
MAX_TRANSCRIPT = 2000
NOON_HOUR = 12

REASON_FLOOR = {
    "closed_room_combustion": "A coal angithi/heater was mentioned together with a closed room (safety rule).",
    "co_symptoms": "Possible carbon-monoxide or emergency symptoms were mentioned (safety rule).",
    "fall_or_injury": "A fall or injury was mentioned (safety rule).",
}
REASON_VENTILATED = "Heater or angithi running overnight; keep ventilation open (safety rule)."


class HttpError(Exception):
    def __init__(self, status, message, code=None):
        super().__init__(message)
        self.status, self.message, self.code = status, message, code or "error"


def _resp(status, body):
    return {"statusCode": status, "headers": {"Content-Type": "application/json"},
            "body": json.dumps(body, ensure_ascii=False)}


def _json_body(event):
    raw = event.get("body") or ""
    if event.get("isBase64Encoded"):
        raw = base64.b64decode(raw).decode("utf-8")
    try:
        data = json.loads(raw or "{}")
    except ValueError:
        raise HttpError(400, "body must be valid JSON", "bad_json")
    if not isinstance(data, dict):
        raise HttpError(400, "body must be a JSON object", "bad_json")
    return data


def _elder_or_404(elder_id):
    if not isinstance(elder_id, str) or not ID_RE.match(elder_id):
        raise HttpError(400, "invalid elder id", "bad_id")
    e = store.get_elder(elder_id)
    if not e:
        raise HttpError(404, "elder not found", "not_found")
    return e


def _num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None


# ------------------------------------------------------------------ routes
def question_hi(mode, cold, temp):
    if mode == "morning":
        return "सुप्रभात! रात कैसी गुज़री? क्या आपको ठंड लगी? अब तबीयत कैसी है?"
    if cold:
        t = "आज रात %d° होगी।" % round(temp) if temp is not None else "आज रात बहुत ठंड होगी।"
        return t + " अंगीठी या हीटर कमरे में है? खिड़की थोड़ी खुली है? दो कंबल हैं?"
    return "आज रात ठंड ज़्यादा नहीं है। फिर भी बताइए, आप कैसी हैं? कंबल है?"


def get_elder(elder_id, query, now=None):
    now = now or clock.now_ist()
    e = _elder_or_404(elder_id)
    force = query.get("forceCold") in ("1", "true", "yes")
    today, yday = clock.date_str(now), clock.yesterday_str(now)
    rec_today = store.get_coldnight(elder_id, today)
    rec_yday = store.get_coldnight(elder_id, yday)

    morning_window = now.hour < NOON_HOUR and rec_yday is not None
    mode = "morning" if morning_window and not force else "night"
    if query.get("mode") in ("night", "morning"):  # dev/demo override (additive, optional)
        mode = query["mode"]

    fc = jobs.forecast_for(e)
    temp_now = fc["tempNowC"] if fc else None
    min_c = fc["tonightMinC"] if fc else None
    rec = rec_yday if mode == "morning" and rec_yday else (rec_today or rec_yday)
    if min_c is None and rec:
        min_c = rec.get("minTempC")
    cold = bool(rec_today or morning_window or force
                or (min_c is not None and min_c <= jobs.threshold_of(e)))
    if force and min_c is None:
        min_c = jobs.simulated_min(e)
    return 200, {
        "name": e.get("name"), "city": e.get("city"), "tempNowC": temp_now,
        "tonightMinC": min_c, "coldNight": cold, "mode": mode,
        "questionHi": question_hi(mode, cold, min_c),
    }


def post_upload_url(event):
    body = _json_body(event)
    _elder_or_404(body.get("elderId"))
    ctype = body.get("contentType")
    try:
        fmt = voice.media_format(ctype)
    except voice.TranscribeError as ex:
        raise HttpError(400, str(ex), "bad_content_type")
    key = "audio/%s/%s.%s" % (body["elderId"], uuid.uuid4().hex, fmt)
    if store.is_local():
        host = os.environ.get("DHOOP_LOCAL_URL", "http://localhost:8787")
        return 200, {"url": "%s/local-upload/%s" % (host, key), "key": key}
    import boto3
    from botocore.config import Config
    s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION", "us-east-1"),
                      config=Config(signature_version="s3v4"))
    url = s3.generate_presigned_url(
        "put_object", Params={"Bucket": os.environ["BUCKET_NAME"], "Key": key, "ContentType": ctype},
        ExpiresIn=300)
    return 200, {"url": url, "key": key}


def _resolve_transcript(body, elder_id):
    t = body.get("transcript")
    if t is not None:
        if not isinstance(t, str):
            raise HttpError(400, "transcript must be a string", "bad_transcript")
        t = t.strip()
        if t:
            return t[:MAX_TRANSCRIPT]
    key = body.get("audioKey")
    if not key:
        raise HttpError(400, "send a transcript or an audioKey", "missing_input")
    if not isinstance(key, str) or not key.startswith("audio/%s/" % elder_id) or ".." in key:
        raise HttpError(400, "invalid audioKey", "bad_audio_key")
    try:
        text = voice.transcribe(os.environ.get("BUCKET_NAME", ""), key, body.get("contentType"))
    except voice.TranscribeError as ex:
        raise HttpError(502, "Speech-to-text failed (%s). Please send a transcript instead." % ex,
                        "transcription_failed")
    if not text:
        raise HttpError(400, "no transcript available; send a transcript (audio transcription is "
                        "disabled in local mode)", "transcript_required")
    return text[:MAX_TRANSCRIPT]


def post_checkin(event, now=None):
    now = now or clock.now_ist()
    body = _json_body(event)
    elder_id = body.get("elderId")
    e = _elder_or_404(elder_id)
    kind = body.get("kind", "night")
    if kind not in ("night", "morning"):
        raise HttpError(400, "kind must be 'night' or 'morning'", "bad_kind")
    transcript = _resolve_transcript(body, elder_id)

    temp = _num(body.get("tempC"))
    if temp is None:
        rec = store.get_coldnight(elder_id, clock.date_str(now)) or \
            store.get_coldnight(elder_id, clock.yesterday_str(now))
        temp = rec.get("minTempC") if rec else None

    out = ai.assess(transcript, kind, e.get("city", ""), temp)
    model = out.pop("model")
    final, signals = risk.apply_floor(transcript, out["risk"], out["signals"])
    reason = out["reason_en"]
    window_open = "closed_room_combustion" in signals and risk.ventilation_open(transcript)
    if final != out["risk"]:  # the safety floor overrode the model: say why, first
        why = " ".join(
            REASON_VENTILATED if (s == "closed_room_combustion" and window_open) else REASON_FLOOR[s]
            for s in signals if s in REASON_FLOOR and s not in out["signals"])
        reason = (why + " " + reason).strip()
    if window_open and "closed" in reason.lower():  # never say "closed room" for an open window
        reason = " ".join(REASON_VENTILATED if k == "closed_room_combustion" else REASON_FLOOR[k]
                          for k in signals if k in REASON_FLOOR)
    reply = risk.ensure_safety_reply(final, out["reply_hi"], transcript, signals)

    audio = voice.synthesize(reply)
    at = clock.iso(now)
    store.add_checkin(e["id"], at, {
        "kind": kind, "transcript": transcript, "risk": final, "signals": signals,
        "reasonEn": reason, "replyHi": reply, "tempC": temp,
    })
    print(json.dumps({"event": "checkin", "elder": e["id"], "risk": final, "model": model}))
    if final == "red":
        alerts.publish(
            "Dhoop RED alert: %s (%s)" % (e.get("name", elder_id), e.get("city", "")),
            "%s may be in danger tonight.\nReason: %s\nThey said: %s\nSignals: %s\nTime: %s\nPlease call %s."
            % (e.get("name", elder_id), reason, transcript, ", ".join(signals), at,
               e.get("phone") or e.get("name", elder_id)))
    return 200, {"transcript": transcript, "risk": final, "signals": signals,
                 "reasonEn": reason, "replyHi": reply, "audioB64": audio or ""}


def get_family(family_id, now=None):
    now = now or clock.now_ist()
    if not ID_RE.match(family_id):
        raise HttpError(400, "invalid family id", "bad_id")
    if not store.get_family(family_id):
        raise HttpError(404, "family not found", "not_found")
    elders = []
    for e in store.list_elders_of_family(family_id):
        rec = store.get_coldnight(e["id"], clock.date_str(now))
        if not rec and now.hour < NOON_HOUR:
            rec = store.get_coldnight(e["id"], clock.yesterday_str(now))
        last = store.latest_checkin(e["id"])
        elders.append({
            "id": e["id"], "name": e.get("name"), "city": e.get("city"), "phone": e.get("phone"),
            "tonightMinC": rec.get("minTempC") if rec else None,
            "coldNight": rec is not None,
            "last": {"risk": last["risk"], "reasonEn": last.get("reasonEn", ""), "at": last["at"],
                     "kind": last.get("kind")} if last else None,
        })
    return 200, {"elders": elders}


def post_demo_trigger(event):
    body = _json_body(event)
    job = body.get("job")
    if job == "coldNight":
        return 200, {"ok": True, "details": jobs.cold_night(force_cold=bool(body.get("forceCold")))}
    if job == "missed":
        return 200, {"ok": True, "details": jobs.missed()}
    raise HttpError(400, "job must be 'coldNight' or 'missed'", "bad_job")


# ------------------------------------------------------------------ router
def route(method, path, query, event):
    path = path.rstrip("/") or "/"
    parts = [p for p in path.split("/") if p]
    if method == "GET" and len(parts) == 2 and parts[0] == "elder":
        return get_elder(parts[1], query)
    if method == "GET" and len(parts) == 2 and parts[0] == "family":
        return get_family(parts[1])
    if method == "POST" and path == "/upload-url":
        return post_upload_url(event)
    if method == "POST" and path == "/checkin":
        return post_checkin(event)
    if method == "POST" and path == "/demo/trigger":
        return post_demo_trigger(event)
    raise HttpError(404, "no such route", "not_found")


def handler(event, context=None):
    try:
        http = (event.get("requestContext") or {}).get("http") or {}
        method = (http.get("method") or event.get("httpMethod") or "GET").upper()
        path = event.get("rawPath") or http.get("path") or event.get("path") or "/"
        if method == "OPTIONS":  # normally answered by the Function URL CORS config
            return {"statusCode": 204, "headers": {}, "body": ""}
        status, body = route(method, path, event.get("queryStringParameters") or {}, event)
        return _resp(status, body)
    except HttpError as e:
        return _resp(e.status, {"error": e.code, "message": e.message})
    except Exception as e:  # never leak internals
        print("unhandled error: %s: %s" % (type(e).__name__, e))
        return _resp(500, {"error": "internal", "message": "internal error"})
