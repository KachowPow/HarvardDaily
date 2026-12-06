"""
Cambridge weather from the National Weather Service, plus a "what to wear" note.

api.weather.gov is free and needs no key, only a User-Agent. Harvard Yard
(42.3744, -71.1169) sits in the Boston office's grid square BOX/69,101; that's what
/points/42.3744,-71.1169 returns, so we call the grid's forecasts directly.

The "what to wear" note is plain rules over the next 12 hours (feels-like temperature,
rain/snow chance, wind), not a model, so it's predictable and easy to tweak below.

CLI:   python weather_client.py
"""

#Code below is AI generated 
from __future__ import annotations

import re
import sys
from datetime import datetime

import requests

GRID_URL = "https://api.weather.gov/gridpoints/BOX/69,101"
USER_AGENT = "TheHarvardDaily/1.0 (student dashboard)"
TIMEOUT = 15
HOURS_AHEAD = 12


class WeatherError(RuntimeError):
    """The weather service couldn't be reached or answered with something unexpected."""


def _mph(wind: object) -> int:
    """'13 to 16 mph' -> 16 (the top of the range)."""
    numbers = [int(n) for n in re.findall(r"\d+", str(wind or ""))]
    return max(numbers) if numbers else 0


def _pop(period: dict) -> int:
    return int(((period.get("probabilityOfPrecipitation") or {}).get("value")) or 0)

#This is the Weather Service's wind-chill formula, we handwrote
def feels_like(temp_f: float, wind_mph: float) -> float:
    """NWS wind chill (valid at or below 50°F with wind above 3 mph); otherwise the air temp."""
    if temp_f <= 50 and wind_mph > 3:
        v = wind_mph ** 0.16
        return round(35.74 + 0.6215 * temp_f - 35.75 * v + 0.4275 * temp_f * v)
    return temp_f


# ---------------------------------------------------------------- what to wear

def what_to_wear(hours: list[dict]) -> list[str]:
    """A few short sentences for the next ~12 hours of forecast."""
    if not hours:
        return []
    feels = [h["feels_like"] for h in hours]
    coldest, warmest = min(feels), max(feels)  # compare like with like, so wind chill alone isn't a "swing"
    rain = max(h["precip"] for h in hours)
    wind = max(h["wind_mph"] for h in hours)
    words = " ".join(h["short"].lower() for h in hours)
    snowy = any(w in words for w in ("snow", "flurries", "sleet", "wintry", "ice"))
    stormy = "thunder" in words
#Snippet below written by us
    if coldest <= 15:
        notes = ["Bundle up: heavy winter coat, hat, gloves and a scarf."]
    elif coldest <= 30:
        notes = ["Winter coat, hat and gloves."]
    elif coldest <= 42:
        notes = ["A warm coat, with layers underneath."]
    elif coldest <= 52:
        notes = ["A jacket or a warm sweater."]
    elif coldest <= 62:
        notes = ["A light jacket or long sleeves."]
    elif coldest <= 74:
        notes = ["T-shirt weather, maybe a light layer for later."]
    else:
        notes = ["Light, breathable clothes. Bring water."]

    if warmest - coldest >= 15:
        notes.append(f"Wear layers: it feels like {round(coldest)}° at the coldest and gets up to {round(warmest)}°.")
    if snowy and rain >= 30:
        notes.append("Snow or ice is possible, so wear waterproof boots.")
    elif rain >= 60:
        notes.append("Rain is likely: bring an umbrella or a rain jacket." if wind < 20
                     else "Rain and wind: a hooded rain jacket beats an umbrella today.")
    elif rain >= 30:
        notes.append("There's a chance of rain, so a small umbrella is worth packing.")
    if stormy:
        notes.append("Thunderstorms are possible.")
    if wind >= 20 and not (rain >= 60 and not snowy):
        notes.append(f"It's windy (gusts to about {wind} mph), so pick something that zips.")
    return notes


# ---------------------------------------------------------------- parsing

def parse_hourly(data: dict, now: datetime | None = None, hours_ahead: int = HOURS_AHEAD) -> list[dict]:
    periods = ((data or {}).get("properties") or {}).get("periods") or []
    out = []
    for p in periods:
        try:
            start = datetime.fromisoformat(p["startTime"])
            end = datetime.fromisoformat(p["endTime"])
            temp = float(p["temperature"])
        except (KeyError, TypeError, ValueError):
            continue
        if now and end <= now:
            continue
        wind = _mph(p.get("windSpeed"))
        out.append({
            "time": start.isoformat(),
            "temp": round(temp),
            "feels_like": feels_like(temp, wind),
            "precip": _pop(p),
            "wind_mph": wind,
            "short": str(p.get("shortForecast") or ""),
            "is_day": bool(p.get("isDaytime")),
        })
        if len(out) == hours_ahead:
            break
    return out


def parse_daily(data: dict) -> list[dict]:
    periods = ((data or {}).get("properties") or {}).get("periods") or []
    return [{
        "name": str(p.get("name") or ""),
        "temp": p.get("temperature"),
        "is_day": bool(p.get("isDaytime")),
        "short": str(p.get("shortForecast") or ""),
        "detail": str(p.get("detailedForecast") or ""),
        "precip": _pop(p),
    } for p in periods[:4]]


def build_weather(hourly: dict, daily: dict, now: datetime | None = None) -> dict:
    hours = parse_hourly(hourly, now)
    if not hours:
        raise WeatherError("The weather service returned no forecast.")
    return {
        "now": hours[0],
        "next_hours": hours,
        "low": min(h["temp"] for h in hours),
        "high": max(h["temp"] for h in hours),
        "max_precip": max(h["precip"] for h in hours),
        "periods": parse_daily(daily),
        "wear": what_to_wear(hours),
        "source_url": "https://forecast.weather.gov/MapClick.php?lat=42.3744&lon=-71.1169",
    }


# ---------------------------------------------------------------- network

def _get(url: str, session=None) -> dict:
    try:
        res = (session or requests).get(url, headers={"User-Agent": USER_AGENT, "Accept": "application/geo+json"},
                                        timeout=TIMEOUT)
        res.raise_for_status()
        return res.json()
    except (requests.RequestException, ValueError) as exc:
        raise WeatherError(f"Couldn't reach the National Weather Service: {exc}") from exc


def fetch_weather(session=None) -> dict:
    hourly = _get(f"{GRID_URL}/forecast/hourly", session)
    daily = _get(f"{GRID_URL}/forecast", session)
    return build_weather(hourly, daily, datetime.now().astimezone())


if __name__ == "__main__":
    try:
        w = fetch_weather()
    except WeatherError as exc:
        sys.exit(str(exc))
    n = w["now"]
    print(f"Now {n['temp']}°F (feels {n['feels_like']}°), {n['short']}")
    print(f"Next 12h: {w['low']}°–{w['high']}°, rain chance up to {w['max_precip']}%")
    for line in w["wear"]:
        print(" -", line)
