"""Scheduled jobs: cold_night() at 19:00 IST and missed() at 10:00 IST.

Callable from /demo/trigger and as EventBridge Scheduler Lambda handlers.
"""
import json

from lib import alerts, clock, store, weather

DEFAULT_THRESHOLD_C = 8


def threshold_of(elder):
    t = elder.get("thresholdC")
    return DEFAULT_THRESHOLD_C if t is None else t


def simulated_min(elder):
    """Demo temperature used only when forceCold is set and the forecast is unreachable."""
    return threshold_of(elder) - 4


def forecast_for(elder):
    """(forecast dict or None). Never raises."""
    try:
        return weather.get_forecast(elder["lat"], elder["lon"])
    except (weather.WeatherError, KeyError):
        return None


def cold_night(force_cold=False, now=None):
    """Write COLDNIGHT#<today> for every elder whose forecast low is <= threshold
    (or for all elders when force_cold). Returns details."""
    now = now or clock.now_ist()
    date, created = clock.date_str(now), clock.iso(now)
    details = {"date": date, "elders": {}}
    for elder in store.list_all_elders():
        eid = elder["id"]
        fc = forecast_for(elder)
        min_c = fc["tonightMinC"] if fc else None
        thr = threshold_of(elder)
        entry = {"minTempC": min_c, "thresholdC": thr, "coldNight": False}
        if fc is None:
            entry["forecast"] = "unavailable"
        if force_cold or (min_c is not None and min_c <= thr):
            if min_c is None:
                min_c = simulated_min(elder)
                entry["minTempC"], entry["simulated"] = min_c, True
            store.put_coldnight(eid, date, min_c, created)
            entry["coldNight"] = True
        details["elders"][eid] = entry
    return details


def _relevant_coldnight(elder_id, now):
    """Most recent cold night from yesterday or today, else None."""
    for d in (clock.date_str(now), clock.yesterday_str(now)):
        rec = store.get_coldnight(elder_id, d)
        if rec:
            return rec
    return None


def missed(now=None):
    """After a cold night, alert the family if there is no morning check-in since it began."""
    now = now or clock.now_ist()
    details = {"alerted": [], "skipped": {}}
    for elder in store.list_all_elders():
        eid = elder["id"]
        cn = _relevant_coldnight(eid, now)
        if not cn:
            details["skipped"][eid] = "no recent cold night"
            continue
        since = cn.get("createdAt", "")
        morning = [c for c in store.list_checkins(eid) if c.get("kind") == "morning" and c["at"] > since]
        if morning:
            details["skipped"][eid] = "morning check-in received"
            continue
        last = store.latest_checkin(eid)
        fam = store.get_family(elder.get("familyId", "")) or {}
        subject = "Dhoop: no morning check-in from %s" % elder.get("name", eid)
        msg = (
            "%s (%s) has not checked in this morning after a cold night (low %s C).\n"
            "Last check-in: %s.\nPlease call %s%s." % (
                elder.get("name", eid), elder.get("city", ""), cn.get("minTempC", "?"),
                ("%s at %s (risk %s)" % (last.get("kind"), last["at"], last.get("risk"))) if last else "none",
                elder.get("name", eid), (" on " + elder["phone"]) if elder.get("phone") else ""))
        sent = alerts.publish(subject, msg)
        details["alerted"].append({"elderId": eid, "sent": sent, "familyEmail": fam.get("email")})
    return details


# ---- Lambda entry points (EventBridge Scheduler) ----
def cold_night_handler(event, context):
    out = cold_night()
    print(json.dumps(out))
    return out


def missed_handler(event, context):
    out = missed()
    print(json.dumps(out))
    return out
