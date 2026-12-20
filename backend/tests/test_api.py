import datetime as dt
import json

import pytest

import api
import jobs
import seed
from lib import ai, alerts, clock, risk, store, voice, weather

IST = clock.IST
NIGHT = dt.datetime(2026, 12, 20, 21, 0, tzinfo=IST)
MORNING = dt.datetime(2026, 12, 21, 7, 30, tzinfo=IST)


@pytest.fixture(autouse=True)
def seeded():
    seed.run(use_geocode=False)


def call(method, path, body=None, query=None):
    ev = {"requestContext": {"http": {"method": method}}, "rawPath": path,
          "queryStringParameters": query or {}, "body": json.dumps(body) if body is not None else None}
    r = api.handler(ev, None)
    return r["statusCode"], json.loads(r["body"]) if r["body"] else None, r


def at(monkeypatch, when):
    monkeypatch.setattr(clock, "now_ist", lambda: when)


def fc(monkeypatch, now_c, min_c):
    monkeypatch.setattr(weather, "get_forecast", lambda lat, lon: {"tempNowC": now_c, "tonightMinC": min_c})


# ---- GET /elder
def test_elder_night_cold_by_forecast(monkeypatch):
    at(monkeypatch, NIGHT)
    fc(monkeypatch, 9, 4.0)
    s, b, r = call("GET", "/elder/nani")
    assert s == 200 and b["coldNight"] is True and b["mode"] == "night" and b["tonightMinC"] == 4.0
    assert b["name"] == "Nani" and b["city"] == "Lucknow" and "4" in b["questionHi"]
    assert set(b) == {"name", "city", "tempNowC", "tonightMinC", "coldNight", "mode", "questionHi"}
    assert not any(k.lower().startswith("access-control") for k in r["headers"])  # CORS trap


def test_elder_warm_night(monkeypatch):
    at(monkeypatch, NIGHT)
    fc(monkeypatch, 15, 12)
    s, b, _ = call("GET", "/elder/nani")
    assert b["coldNight"] is False


def test_elder_force_cold_and_offline(monkeypatch):
    at(monkeypatch, NIGHT)
    s, b, _ = call("GET", "/elder/nani", query={"forceCold": "1"})
    assert b["coldNight"] is True and b["tonightMinC"] == 4 and b["tempNowC"] is None


def test_elder_morning_mode(monkeypatch):
    at(monkeypatch, NIGHT)
    fc(monkeypatch, 9, 4)
    call("POST", "/demo/trigger", {"job": "coldNight"})
    at(monkeypatch, MORNING)
    s, b, _ = call("GET", "/elder/nani")
    assert b["mode"] == "morning" and b["coldNight"] is True
    assert "सुप्रभात" in b["questionHi"]


def test_elder_404_and_bad_id():
    assert call("GET", "/elder/ghost")[0] == 404
    assert call("GET", "/elder/Bad%20Id")[0] == 400


# ---- POST /checkin
def checkin(transcript, **kw):
    return call("POST", "/checkin", dict({"elderId": "nani", "kind": "night", "transcript": transcript}, **kw))


def test_checkin_red_publishes(monkeypatch):
    at(monkeypatch, NIGHT)
    s, b, _ = checkin("Haan beta, angithi jala ke so rahi hoon, khidki band hai")
    assert s == 200
    assert set(b) == {"transcript", "risk", "signals", "reasonEn", "replyHi", "audioB64", "transcriptSource"}
    assert b["transcriptSource"] == "text"
    assert b["risk"] == "red" and "closed_room_combustion" in b["signals"]
    assert b["audioB64"] == ""  # local mode: no polly
    assert len(alerts.OUTBOX) == 1 and "RED" in alerts.OUTBOX[0]["subject"]
    assert store.latest_checkin("nani")["risk"] == "red"


def test_checkin_symptoms_reply_has_112(monkeypatch):
    at(monkeypatch, NIGHT)
    s, b, _ = checkin("mujhe chakkar aa raha hai")
    assert b["risk"] == "red" and "112" in b["replyHi"] and "co_symptoms" in b["signals"]


def test_checkin_green_no_alert(monkeypatch):
    at(monkeypatch, NIGHT)
    s, b, _ = checkin("sab theek hai, khana khaya")
    assert b["risk"] == "green" and alerts.OUTBOX == []


def test_floor_overrides_model(monkeypatch):
    at(monkeypatch, NIGHT)
    monkeypatch.setattr(ai, "assess", lambda *a, **k: {
        "risk": "green", "signals": [], "reason_en": "All fine.", "reply_hi": "सब ठीक है।", "model": "m"})
    s, b, _ = checkin("heater chalu hai aur darwaza band hai")
    assert b["risk"] == "red" and b["reasonEn"].startswith("A coal angithi/heater")
    assert b["replyHi"].startswith(risk.SAFETY_ACTION_HI) and alerts.OUTBOX


def test_checkin_validation():
    assert call("POST", "/checkin", {"elderId": "nani"})[0] == 400  # no transcript/audio
    assert call("POST", "/checkin", {"elderId": "nani", "transcript": "x", "kind": "lunch"})[0] == 400
    assert call("POST", "/checkin", {"elderId": "ghost", "transcript": "x"})[0] == 404
    assert call("POST", "/checkin", {"transcript": "x"})[0] == 400
    assert call("POST", "/checkin", {"elderId": "nani", "transcript": 5})[0] == 400
    ev = {"requestContext": {"http": {"method": "POST"}}, "rawPath": "/checkin", "body": "{nope"}
    assert api.handler(ev)["statusCode"] == 400
    ev["body"] = "[1]"
    assert api.handler(ev)["statusCode"] == 400


def test_checkin_audio_local_needs_transcript():
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/nani/x.webm",
                                         "contentType": "audio/webm"})
    assert s == 400 and b["error"] == "transcript_required"
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/dadaji/x.webm",
                                         "contentType": "audio/webm"})
    assert s == 400 and b["error"] == "bad_audio_key"


def test_checkin_audio_transcribed(monkeypatch):
    monkeypatch.setattr(voice, "transcribe", lambda bkt, key, ct, **kw: "kambal kam hain, thand lag rahi hai")
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/nani/x.webm",
                                         "contentType": "audio/webm"})
    assert s == 200 and b["transcript"].startswith("kambal") and b["risk"] == "amber"
    assert b["transcriptSource"] == "transcribe"


def test_checkin_transcribe_failure_clear_error(monkeypatch):
    def boom(*a, **kw):
        raise voice.TranscribeError("job failed")

    monkeypatch.setattr(voice, "transcribe", boom)
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/nani/x.webm",
                                         "contentType": "audio/webm"})
    assert s == 502 and b["error"] == "transcription_failed" and "transcript" in b["message"]
    # but a transcript sent alongside wins and skips Transcribe entirely
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/nani/x.webm",
                                         "contentType": "audio/webm", "transcript": "theek hoon"})
    assert s == 200 and b["transcript"] == "theek hoon" and b["transcriptSource"] == "browser"


def test_polly_audio_included(monkeypatch):
    monkeypatch.setattr(voice, "synthesize", lambda t: "QUJD")
    assert checkin("theek hoon")[1]["audioB64"] == "QUJD"


# ---- POST /upload-url
def test_upload_url_local():
    s, b, _ = call("POST", "/upload-url", {"elderId": "nani", "contentType": "audio/webm"})
    assert s == 200 and b["key"].startswith("audio/nani/") and b["key"].endswith(".webm")
    assert b["url"].endswith(b["key"])
    assert call("POST", "/upload-url", {"elderId": "nani", "contentType": "text/html"})[0] == 400
    assert call("POST", "/upload-url", {"elderId": "ghost", "contentType": "audio/webm"})[0] == 404


def test_upload_url_presigned(monkeypatch):
    monkeypatch.delenv("DHOOP_LOCAL")
    monkeypatch.setenv("BUCKET_NAME", "my-bucket")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "AKIAFAKE")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "fake")
    monkeypatch.setattr(store, "get_elder", lambda i: {"id": i, "name": "N"})
    s, b, _ = call("POST", "/upload-url", {"elderId": "nani", "contentType": "audio/mp4"})
    assert s == 200 and "my-bucket" in b["url"] and "X-Amz-Expires=300" in b["url"] and b["key"].endswith(".mp4")


# ---- GET /family
def test_family_flow(monkeypatch):
    at(monkeypatch, NIGHT)
    s, b, _ = call("GET", "/family/sharma")
    assert s == 200 and [e["id"] for e in b["elders"]] == ["nani", "dadaji"]
    assert all(e["last"] is None and e["coldNight"] is False for e in b["elders"])
    call("POST", "/demo/trigger", {"job": "coldNight", "forceCold": True})
    checkin("angithi band kamre mein hai")
    s, b, _ = call("GET", "/family/sharma")
    nani = b["elders"][0]
    assert nani["coldNight"] is True and nani["tonightMinC"] == 4 and nani["phone"] == "+910000000001"
    assert nani["last"]["risk"] == "red" and set(nani["last"]) >= {"risk", "reasonEn", "at"}
    assert b["elders"][1]["last"] is None
    assert call("GET", "/family/nobody")[0] == 404


# ---- demo trigger / jobs
def test_demo_trigger_cold_and_missed(monkeypatch):
    at(monkeypatch, NIGHT)
    fc(monkeypatch, 14, 12)  # warm -> no cold night
    s, b, _ = call("POST", "/demo/trigger", {"job": "coldNight"})
    assert s == 200 and b["ok"] and b["details"]["elders"]["nani"]["coldNight"] is False
    assert store.get_coldnight("nani", "2026-12-20") is None
    s, b, _ = call("POST", "/demo/trigger", {"job": "missed"})
    assert b["details"]["alerted"] == [] and b["details"]["skipped"]["nani"] == "no recent cold night"

    s, b, _ = call("POST", "/demo/trigger", {"job": "coldNight", "forceCold": True})
    assert b["details"]["elders"]["nani"]["coldNight"] is True
    assert store.get_coldnight("nani", "2026-12-20")["minTempC"] == 12  # real forecast kept

    s, b, _ = call("POST", "/demo/trigger", {"job": "missed"})
    assert sorted(a["elderId"] for a in b["details"]["alerted"]) == ["dadaji", "nani"]
    assert len(alerts.OUTBOX) == 2 and "no morning check-in" in alerts.OUTBOX[0]["subject"]


def test_missed_skips_when_morning_checkin(monkeypatch):
    at(monkeypatch, NIGHT)
    jobs.cold_night(force_cold=True, now=NIGHT)
    at(monkeypatch, MORNING)
    call("POST", "/checkin", {"elderId": "nani", "kind": "morning", "transcript": "theek hoon"})
    d = jobs.missed(now=MORNING)
    assert d["skipped"]["nani"] == "morning check-in received"
    assert [a["elderId"] for a in d["alerted"]] == ["dadaji"]


def test_cold_night_threshold_boundary(monkeypatch):
    fc(monkeypatch, 10, 8)  # == threshold counts as cold
    d = jobs.cold_night(now=NIGHT)
    assert d["elders"]["nani"]["coldNight"] is True


def test_demo_trigger_bad_job():
    assert call("POST", "/demo/trigger", {"job": "nope"})[0] == 400
    assert call("POST", "/demo/trigger", {})[0] == 400


# ---- router
def test_unknown_routes_and_methods():
    assert call("GET", "/nope")[0] == 404
    assert call("DELETE", "/checkin")[0] == 404
    assert call("GET", "/checkin")[0] == 404
    assert call("GET", "/elder")[0] == 404


def test_internal_error_hidden(monkeypatch):
    monkeypatch.setattr(store, "get_elder", lambda i: 1 / 0)
    s, b, _ = call("GET", "/elder/nani")
    assert s == 500 and b["message"] == "internal error"


def test_seed_values():
    e = store.get_elder("nani")
    assert e["city"] == "Lucknow" and e["phone"] == "+910000000001" and e["thresholdC"] == 8
    assert store.get_elder("dadaji")["city"] == "Amritsar"
    assert store.get_family("sharma")["email"] == "monkeydturture@gmail.com"


def test_fall_not_called_co(monkeypatch):
    at(monkeypatch, NIGHT)
    s, b, _ = checkin("main bathroom mein gir gayi thi")
    assert b["risk"] == "red" and b["signals"] == ["fall_or_injury"]
    assert "112" in b["replyHi"] and "अंगीठी" not in b["replyHi"]
    msg = alerts.OUTBOX[0]["message"] + b["reasonEn"]
    assert "carbon" not in msg.lower() and "fall" in b["reasonEn"].lower()


def test_open_window_reason_not_closed_room(monkeypatch):
    at(monkeypatch, NIGHT)
    monkeypatch.setattr(ai, "assess", lambda *a, **k: {
        "risk": "amber", "signals": [], "reason_en": "Heater in a closed room.", "reply_hi": "ठीक है।", "model": "m"})
    s, b, _ = checkin("angithi jali hai, khidki khuli hai")
    assert b["risk"] == "red" and "closed" not in b["reasonEn"].lower()
    assert "ventilation open" in b["reasonEn"]
    # an explicit "band" keeps the closed-room wording
    s, b, _ = checkin("angithi jali hai, khidki band hai")
    assert "angithi/heater was mentioned together with a closed room" in b["reasonEn"].lower() or \
        "closed room" in b["reasonEn"].lower()


# ---- D: Transcribe first, browser transcript only as fallback
def test_transcribe_preferred_over_browser(monkeypatch):
    monkeypatch.setattr(voice, "transcribe", lambda *a, **kw: "transcribe text")
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/nani/x.webm",
                                         "contentType": "audio/webm", "transcript": "browser text"})
    assert b["transcript"] == "transcribe text" and b["transcriptSource"] == "transcribe"


def test_empty_transcribe_falls_back_to_browser(monkeypatch):
    monkeypatch.setattr(voice, "transcribe", lambda *a, **kw: "  ")
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/nani/x.webm",
                                         "contentType": "audio/webm", "transcript": "browser text"})
    assert b["transcript"] == "browser text" and b["transcriptSource"] == "browser"


# ---- C: time budget
def test_checkin_time_budget(monkeypatch):
    t = [1000.0]
    monkeypatch.setattr(api, "CLOCK", lambda: t[0])
    seen = {}

    def fake_transcribe(bucket, key, ct, budget_s):
        seen["transcribe"] = budget_s
        t[0] += 55  # slower than asked
        return "theek hoon"

    def fake_assess(transcript, kind, city, temp, budget_s):
        seen["llm"] = budget_s
        t[0] += 25
        return {"risk": "green", "signals": [], "reason_en": "ok", "reply_hi": "ठीक", "model": "m"}

    polly = []
    monkeypatch.setattr(voice, "transcribe", fake_transcribe)
    monkeypatch.setattr(ai, "assess", fake_assess)
    monkeypatch.setattr(voice, "synthesize", lambda text: polly.append(text) or "QQ==")
    s, b, _ = call("POST", "/checkin", {"elderId": "nani", "audioKey": "audio/nani/x.webm",
                                         "contentType": "audio/webm"})
    assert s == 200
    assert seen["transcribe"] <= 40
    assert seen["llm"] == 80 - 55 - 10  # only the remaining budget minus the reserve
    assert b["audioB64"] == "" and polly == []  # out of time: Polly skipped, reply still returned


def test_checkin_budget_normal_path(monkeypatch):
    t = [0.0]
    monkeypatch.setattr(api, "CLOCK", lambda: t[0])
    seen = {}
    monkeypatch.setattr(ai, "assess", lambda *a, **kw: seen.update(kw) or
                        {"risk": "green", "signals": [], "reason_en": "ok", "reply_hi": "ठीक", "model": "m"})
    checkin("theek hoon")
    assert seen["budget_s"] == 30  # min(30, 80 - 0 - 10)


def test_lambda_context_caps_budget(monkeypatch):
    class Ctx:
        def get_remaining_time_in_millis(self):
            return 40000

    seen = {}
    monkeypatch.setattr(ai, "assess", lambda *a, **kw: seen.update(kw) or
                        {"risk": "green", "signals": [], "reason_en": "ok", "reply_hi": "ठीक", "model": "m"})
    ev = {"requestContext": {"http": {"method": "POST"}}, "rawPath": "/checkin",
          "body": json.dumps({"elderId": "nani", "transcript": "theek hoon"})}
    assert api.handler(ev, Ctx())["statusCode"] == 200
    assert seen["budget_s"] <= 25  # (40 - 5) - 10


# ---- E: demo token + red alert throttle
def test_demo_token(monkeypatch):
    monkeypatch.setenv("DEMO_TOKEN", "s3cret")
    ev = {"requestContext": {"http": {"method": "POST"}}, "rawPath": "/demo/trigger",
          "body": json.dumps({"job": "missed"}), "headers": {}}
    assert api.handler(ev)["statusCode"] == 403
    ev["headers"] = {"x-demo-token": "wrong"}
    assert api.handler(ev)["statusCode"] == 403
    ev["headers"] = {"X-Demo-Token": "s3cret"}
    assert api.handler(ev)["statusCode"] == 200
    monkeypatch.delenv("DEMO_TOKEN")
    ev["headers"] = {}
    assert api.handler(ev)["statusCode"] == 200  # open when unset


def test_red_alert_throttled_10_min(monkeypatch):
    at(monkeypatch, NIGHT)
    assert checkin("angithi band kamre mein hai")[1]["risk"] == "red"
    assert len(alerts.OUTBOX) == 1
    at(monkeypatch, NIGHT + dt.timedelta(minutes=5))
    assert checkin("angithi band kamre mein hai")[1]["risk"] == "red"
    assert len(alerts.OUTBOX) == 1  # throttled, check-in still stored and answered
    assert len(store.list_checkins("nani")) == 2
    at(monkeypatch, NIGHT + dt.timedelta(minutes=11))
    checkin("angithi band kamre mein hai")
    assert len(alerts.OUTBOX) == 2
    # another elder is not throttled
    call("POST", "/checkin", {"elderId": "dadaji", "transcript": "heater band kamre mein"})
    assert len(alerts.OUTBOX) == 3


# ---- G: family `last` only inside the current cold-night window
def test_family_last_only_in_window(monkeypatch):
    # old red from a previous night, no cold night today -> grey
    at(monkeypatch, dt.datetime(2026, 12, 18, 23, 0, tzinfo=IST))
    checkin("angithi band kamre mein hai")
    at(monkeypatch, NIGHT)
    s, b, _ = call("GET", "/family/sharma")
    assert b["elders"][0]["last"] is None
    # cold night recorded today (19:00); a check-in before 18:00 is outside the window
    jobs.cold_night(force_cold=True, now=NIGHT.replace(hour=19))
    assert call("GET", "/family/sharma")[1]["elders"][0]["last"] is None
    checkin("angithi band kamre mein hai")
    assert call("GET", "/family/sharma")[1]["elders"][0]["last"]["risk"] == "red"
    # next morning (before noon) the same window still counts
    at(monkeypatch, MORNING)
    assert call("GET", "/family/sharma")[1]["elders"][0]["last"]["risk"] == "red"


# ---- B (api level): fall 112 flagged by the model only
def test_model_flagged_fall_gets_112(monkeypatch):
    at(monkeypatch, NIGHT)
    monkeypatch.setattr(ai, "assess", lambda *a, **k: {
        "risk": "red", "signals": ["fall_or_injury"], "reason_en": "Fall.", "reply_hi": "आराम कीजिए।", "model": "m"})
    s, b, _ = checkin("mujhe thodi takleef hai")
    assert "112" in b["replyHi"]


def test_family_last_demo_afternoon_window(monkeypatch):
    afternoon = dt.datetime(2026, 12, 20, 14, 0, tzinfo=IST)
    at(monkeypatch, afternoon)
    jobs.cold_night(force_cold=True, now=afternoon)
    at(monkeypatch, afternoon + dt.timedelta(minutes=5))
    checkin("angithi band kamre mein hai")
    assert call("GET", "/family/sharma")[1]["elders"][0]["last"]["risk"] == "red"
