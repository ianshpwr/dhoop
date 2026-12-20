"""IST time helpers (single place so tests can pass `now` explicitly)."""
import datetime as dt

IST = dt.timezone(dt.timedelta(hours=5, minutes=30), "IST")


def now_ist():
    return dt.datetime.now(IST)


def iso(now):
    return now.astimezone(IST).isoformat(timespec="milliseconds")


def date_str(now):
    return now.astimezone(IST).strftime("%Y-%m-%d")


def yesterday_str(now):
    return date_str(now - dt.timedelta(days=1))
