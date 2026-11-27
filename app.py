"""
The Harvard Daily — local web server.

Run:   python app.py
Open:  http://127.0.0.1:8000

Where the menu data comes from, in order:
  1. data/menus/<date>.json or data/today.json  (written by the daily GitHub Action)
  2. the live HUDS API, if HUDS_API_KEY is set  (cached for 30 minutes)
  3. sample_recipes.json                         (made-up data, so the page works with no key)
"""
from __future__ import annotations

import json
import os
import time
from datetime import date
from pathlib import Path

from flask import Flask, jsonify, render_template, request

import crimson_client as cc
import events_client as ec
import hours_client as hrs
import huds_client as hc
import transit_client as tc
import weather_client as wc

ROOT = Path(__file__).resolve().parent
DATA_DIR = ROOT / "data"
SAMPLE_FILE = ROOT / "sample_recipes.json"
CACHE_SECONDS = 30 * 60
NEWS_CACHE_SECONDS = 15 * 60

app = Flask(__name__)
_cache: dict[tuple[str, bool], tuple[float, dict]] = {}
_news_cache: tuple[float, list[dict]] | None = None
EVENTS_CACHE_SECONDS = 30 * 60
_events_cache: dict[str, tuple[float, dict]] = {}

# Transit: the map (routes, stops, lines) barely changes; live positions change by the second.
# MBTA allows 20 requests/min without a key, so its cache keeps us well under that.
TRANSIT_MAP_SECONDS = 6 * 60 * 60
SHUTTLE_LIVE_SECONDS = 10
MBTA_LIVE_SECONDS = 30
_transit_cache: dict[str, tuple[float, object]] = {}


def _cached(key: str, max_age: float, fetch):
    """Return a fresh-enough cached value, or fetch. On failure, fall back to a stale copy."""
    hit = _transit_cache.get(key)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    try:
        value = fetch()
    except tc.TransitError:
        if hit:
            return hit[1]
        raise
    _transit_cache[key] = (time.time(), value)
    return value


def _saved_menu(on: date) -> dict | None:
    """Menus the scheduled job already saved. These have staples removed."""
    for path in (DATA_DIR / "menus" / f"{on.isoformat()}.json", DATA_DIR / "today.json"):
        if path.exists():
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("date") == on.isoformat():
                return data
    return None


def _live_menu(on: date, include_staples: bool) -> dict:
    key = (on.isoformat(), include_staples)
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < CACHE_SECONDS:
        return hit[1]
    menu = hc.fetch_daily_menu(hc.HUDSClient(), on, include_staples=include_staples)
    menu["source"] = "live"
    if menu["halls"]:
        _cache[key] = (time.time(), menu)
    elif hit and hit[1]["halls"]:
        # HUDS sometimes answers empty for a while (e.g. during its nightly reload).
        # Keep showing the last real menu for this day instead of a blank page.
        return hit[1]
    # An empty answer is never cached, so the next page load asks HUDS again.
    return menu


def _sample_menu(include_staples: bool) -> dict:
    rows = hc._load_sample(str(SAMPLE_FILE))
    sample_day = next(d for d in (hc.parse_serve_date(r.get("Serve_Date")) for r in rows) if d)
    menu = hc.build_daily_menu(hc.parse_items(rows), sample_day, include_staples=include_staples)
    menu["source"] = "sample"
    return menu


def load_menu(on: date, include_staples: bool = False) -> dict:
    if not include_staples:
        saved = _saved_menu(on)
        if saved:
            return {**saved, "source": "saved"}
    if os.environ.get("HUDS_API_KEY"):
        return _live_menu(on, include_staples)
    return _sample_menu(include_staples)


@app.get("/")
def index():
    return render_template("index.html")


@app.get("/news")
def news():
    return render_template("news.html")


@app.get("/events")
def events():
    return render_template("events.html")


@app.get("/transit")
def transit():
    return render_template("transit.html")


@app.get("/hours")
def hours():
    return render_template("hours.html")


@app.get("/api/menu")
def api_menu():
    raw = request.args.get("date")
    try:
        on = date.fromisoformat(raw) if raw else hc.today_eastern()
    except ValueError:
        return jsonify(error="Use a date like 2026-11-30."), 400
    include_staples = request.args.get("staples") == "1"
    try:
        return jsonify(load_menu(on, include_staples))
    except hc.HUDSError as exc:
        return jsonify(error=str(exc)), 502


@app.get("/api/news")
def api_news():
    """The Crimson's Most Read list, cached so every page view doesn't hit their server."""
    global _news_cache
    if _news_cache and time.time() - _news_cache[0] < NEWS_CACHE_SECONDS:
        return jsonify(articles=_news_cache[1])
    try:
        articles = cc.fetch_most_read(limit=5)
    except cc.CrimsonError as exc:
        if _news_cache:  # stale beats nothing
            return jsonify(articles=_news_cache[1])
        return jsonify(error=str(exc)), 502
    _news_cache = (time.time(), articles)
    return jsonify(articles=articles)


@app.get("/api/events")
def api_events():
    """The next 7 days of the Gazette events calendar, starting today in Cambridge."""
    start = hc.today_eastern()
    key = start.isoformat()
    hit = _events_cache.get(key)
    if hit and time.time() - hit[0] < EVENTS_CACHE_SECONDS:
        return jsonify(hit[1])
    try:
        week = ec.fetch_week(start)
    except ec.EventsError as exc:
        if hit:  # stale beats nothing
            return jsonify(hit[1])
        return jsonify(error=str(exc)), 502
    _events_cache.clear()  # only ever keep the current week
    _events_cache[key] = (time.time(), week)
    return jsonify(week)


@app.get("/api/transit/map")
def api_transit_map():
    """Shuttle routes, stops and route lines, plus where Harvard's T station is."""
    try:
        shuttle_map = _cached("map", TRANSIT_MAP_SECONDS, tc.fetch_shuttle_map)
    except tc.TransitError as exc:
        return jsonify(error=str(exc)), 502
    return jsonify(**shuttle_map, mbta_station=tc.MBTA_STATION)


@app.get("/api/transit/live")
def api_transit_live():
    """Where the shuttles are, predicted shuttle arrivals, and MBTA arrivals at Harvard.
    Each half reports its own error so one feed being down doesn't blank the other."""
    out: dict = {"server_time": int(time.time())}
    try:
        shuttle_map = _cached("map", TRANSIT_MAP_SECONDS, tc.fetch_shuttle_map)
        out["shuttles"] = _cached("shuttle", SHUTTLE_LIVE_SECONDS, lambda: tc.fetch_shuttle_live(shuttle_map))
    except tc.TransitError as exc:
        out["shuttles_error"] = str(exc)
    try:
        out["mbta"] = _cached("mbta", MBTA_LIVE_SECONDS, tc.fetch_mbta_harvard)
    except tc.TransitError as exc:
        out["mbta_error"] = str(exc)
    return jsonify(out)


# Hours and weather change slowly; these caches keep us polite to LibCal (it asks for a
# 10-second crawl delay), Harvard Recreation and the Weather Service.
HOURS_CACHE = {"libraries": 30 * 60, "gyms": 60 * 60, "weather": 15 * 60}
_hours_cache: dict[str, tuple[float, object]] = {}


def _cached_simple(key: str, max_age: float, fetch, errors: tuple):
    hit = _hours_cache.get(key)
    if hit and time.time() - hit[0] < max_age:
        return hit[1]
    try:
        value = fetch()
    except errors:
        if hit:  # stale beats nothing
            return hit[1]
        raise
    _hours_cache[key] = (time.time(), value)
    return value


@app.get("/api/hours")
def api_hours():
    """Next 7 days of hours for Harvard libraries and the MAC + Hemenway gyms.
    Each half reports its own error so one source being down doesn't blank the other."""
    today = hc.today_eastern()
    out: dict = {"start": today.isoformat()}
    try:
        out["gyms"] = _cached_simple(f"gyms:{today}", HOURS_CACHE["gyms"],
                                     lambda: hrs.fetch_gyms(today), (hrs.HoursError,))
        out["gyms_url"] = hrs.REC_HOURS_URL
    except hrs.HoursError as exc:
        out["gyms_error"] = str(exc)
    try:
        out["libraries"] = _cached_simple(f"libraries:{today}", HOURS_CACHE["libraries"],
                                          lambda: hrs.fetch_libraries(today), (hrs.HoursError,))
        out["libraries_url"] = hrs.LIBRARY_HOURS_PAGE
    except hrs.HoursError as exc:
        out["libraries_error"] = str(exc)
    return jsonify(out)


@app.get("/api/weather")
def api_weather():
    try:
        return jsonify(_cached_simple("weather", HOURS_CACHE["weather"], wc.fetch_weather, (wc.WeatherError,)))
    except wc.WeatherError as exc:
        return jsonify(error=str(exc)), 502


if __name__ == "__main__":
    # Local development only. In production (Render) gunicorn runs `app:app` instead, so
    # this block never executes there and the debugger is never exposed to the internet.
    # Port 8000, not Flask's usual 5000: macOS uses 5000 for AirPlay Receiver.
    app.run(debug=os.environ.get("FLASK_DEBUG", "1") == "1", port=int(os.environ.get("PORT", 8000)))
