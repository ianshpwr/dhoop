import pytest

from lib import weather


def sample():
    times = ["2026-12-20T%02d:00" % h for h in range(24)] + ["2026-12-21T%02d:00" % h for h in range(24)]
    temps = [10.0] * 48
    temps[3] = 2.0          # 03:00 today: already past, must be ignored
    temps[24 + 5] = 4.5     # 05:00 tomorrow: tonight's low
    temps[24 + 14] = -3.0   # tomorrow afternoon: outside the window
    return {
        "current": {"time": "2026-12-20T22:30", "temperature_2m": 9.1, "apparent_temperature": 7},
        "hourly": {"time": times, "temperature_2m": temps},
        "daily": {"time": ["2026-12-20", "2026-12-21"], "temperature_2m_min": [2.0, -3.0]},
    }


def test_parse_window_min():
    out = weather.parse_forecast(sample())
    assert out == {"tempNowC": 9.1, "tonightMinC": 4.5}


def test_fallback_to_daily_when_no_hourly():
    d = sample()
    del d["hourly"]
    assert weather.parse_forecast(d)["tonightMinC"] == -3.0


def test_bad_shape():
    with pytest.raises(weather.WeatherError):
        weather.parse_forecast({"nope": 1})
    with pytest.raises(weather.WeatherError):
        weather.parse_forecast({"current": {"time": "2026-12-20T10:00", "temperature_2m": 5}})


def test_get_forecast_uses_url(monkeypatch):
    seen = []
    monkeypatch.setattr(weather, "_get_json", lambda u: seen.append(u) or sample())
    out = weather.get_forecast(26.85, 80.95)
    assert out["tonightMinC"] == 4.5
    assert "latitude=26.85" in seen[0] and "timezone=Asia%2FKolkata" in seen[0] and "forecast_days=2" in seen[0]


def test_network_failure_raises(monkeypatch):
    import urllib.error

    def boom(*a, **k):
        raise urllib.error.URLError("down")

    monkeypatch.setattr(weather.urllib.request, "urlopen", boom)
    with pytest.raises(weather.WeatherError):
        weather.get_forecast(1, 2)


def test_geocode(monkeypatch):
    monkeypatch.setattr(weather, "_get_json", lambda u: {"results": [{"latitude": 1.5, "longitude": 2.5}]})
    assert weather.geocode("X") == (1.5, 2.5)
    monkeypatch.setattr(weather, "_get_json", lambda u: {})
    assert weather.geocode("X") is None

    def fail(u):
        raise weather.WeatherError("x")

    monkeypatch.setattr(weather, "_get_json", fail)
    assert weather.geocode("X") is None


@pytest.mark.live
def test_live_lucknow():
    try:
        out = weather.get_forecast(26.85, 80.95)
    except weather.WeatherError:
        pytest.skip("offline")
    assert -10 < out["tonightMinC"] < 40
