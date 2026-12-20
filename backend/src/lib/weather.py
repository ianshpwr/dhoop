"""Open-Meteo forecast + geocoding (PRD section 9). stdlib only, no API key.

Weather data by Open-Meteo.com (CC BY 4.0).
"""
import json
import urllib.error
import urllib.parse
import urllib.request

FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
GEOCODE_URL = "https://geocoding-api.open-meteo.com/v1/search"
TIMEOUT_S = 8
# "Tonight" window in local (Asia/Kolkata) time: 18:00 today -> 08:00 tomorrow.
NIGHT_START_H, NIGHT_END_H = 18, 8


class WeatherError(Exception):
    pass


def _get_json(url):
    """GET and parse JSON. Tests monkeypatch this."""
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as e:
        raise WeatherError("open-meteo request failed: %s" % type(e).__name__)


def forecast_url(lat, lon):
    q = urllib.parse.urlencode({
        "latitude": lat, "longitude": lon,
        "daily": "temperature_2m_min,temperature_2m_max",
        "hourly": "temperature_2m",
        "current": "temperature_2m,apparent_temperature",
        "timezone": "Asia/Kolkata", "forecast_days": 2,
    }, safe=",")
    return FORECAST_URL + "?" + q


def parse_forecast(data):
    """Return {"tempNowC", "tonightMinC"} from an Open-Meteo response dict."""
    try:
        cur = data["current"]
        now_c = cur["temperature_2m"]
        today = cur["time"][:10]
    except (KeyError, TypeError):
        raise WeatherError("unexpected forecast shape")
    night_min = None
    hourly = data.get("hourly") or {}
    times, temps = hourly.get("time") or [], hourly.get("temperature_2m") or []
    if times and len(times) == len(temps):
        tomorrow = None
        dates = sorted({t[:10] for t in times})
        if today in dates and dates.index(today) + 1 < len(dates):
            tomorrow = dates[dates.index(today) + 1]
        start = "%sT%02d:00" % (today, NIGHT_START_H)
        end = "%sT%02d:00" % (tomorrow, NIGHT_END_H) if tomorrow else None
        window = [v for t, v in zip(times, temps)
                  if v is not None and t >= start and (end is None or t <= end)]
        if window:
            night_min = min(window)
    if night_min is None:  # fall back to the daily minimum (tomorrow morning, else today)
        mins = [m for m in (data.get("daily") or {}).get("temperature_2m_min", []) if m is not None]
        if not mins:
            raise WeatherError("no temperature data")
        night_min = mins[1] if len(mins) > 1 else mins[0]
    return {"tempNowC": now_c, "tonightMinC": night_min}


def get_forecast(lat, lon):
    return parse_forecast(_get_json(forecast_url(lat, lon)))


def geocode(city):
    """(lat, lon) for an Indian city, or None. Used by the seed script only."""
    q = urllib.parse.urlencode({"name": city, "count": 1, "country_code": "IN"})
    try:
        res = _get_json(GEOCODE_URL + "?" + q).get("results") or []
    except WeatherError:
        return None
    if not res:
        return None
    return res[0]["latitude"], res[0]["longitude"]
