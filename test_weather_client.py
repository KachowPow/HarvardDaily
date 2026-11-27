from datetime import datetime

import weather_client as wc


def hour(t, temp, wind="5 mph", pop=0, short="Sunny"):
    return {"startTime": f"2026-11-27T{t:02d}:00:00-05:00", "endTime": f"2026-11-27T{t + 1:02d}:00:00-05:00",
            "temperature": temp, "windSpeed": wind, "probabilityOfPrecipitation": {"value": pop},
            "shortForecast": short, "isDaytime": True}


def feed(*hours):
    return {"properties": {"periods": list(hours)}}


def test_wind_chill_only_when_cold_and_windy():
    assert wc.feels_like(30, 20) == 17
    assert wc.feels_like(30, 2) == 30
    assert wc.feels_like(60, 20) == 60


def test_hourly_skips_past_hours_and_reads_wind_range():
    now = datetime.fromisoformat("2026-11-27T09:30:00-05:00")
    hours = wc.parse_hourly(feed(hour(8, 40), hour(9, 41, "13 to 16 mph"), hour(10, 42)), now)
    assert [h["temp"] for h in hours] == [41, 42]
    assert hours[0]["wind_mph"] == 16


def advice(*hours):
    return " ".join(wc.what_to_wear(wc.parse_hourly(feed(*hours))))


def test_advice_cold_snow():
    text = advice(hour(8, 20, "15 mph", 60, "Snow Likely"), hour(9, 22, "15 mph", 70, "Snow"))
    assert "winter coat" in text.lower() and "waterproof boots" in text and "umbrella" not in text
    assert "layers" not in text  # steady cold + wind isn't a temperature swing


def test_advice_mild_rain_and_layers():
    text = advice(hour(8, 45, "5 mph", 20), hour(12, 63, "5 mph", 70, "Rain"))
    assert "jacket" in text.lower() and "umbrella" in text and "layers" in text


def test_advice_hot_and_windy():
    text = advice(hour(12, 88, "25 mph"), hour(13, 90, "20 to 25 mph"))
    assert "breathable" in text and "windy" in text


def test_build_weather_summary():
    w = wc.build_weather(feed(hour(8, 50, pop=10), hour(9, 55, pop=40)), feed())
    assert (w["now"]["temp"], w["low"], w["high"], w["max_precip"]) == (50, 50, 55, 40)
    assert w["wear"]
