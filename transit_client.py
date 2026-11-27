"""
Harvard shuttles (Passio) and MBTA arrivals at Harvard station.

Shuttles — Harvard's shuttles run on Passio (system 831). Three public sources:
  * Passio GO map data   POST passiogo.com/mapGetData.php?getStops=2
      current routes, colors, stop order and route lines (what the Passio GO app draws)
  * GTFS-realtime JSON   passio3.com/harvard/passioTransit/gtfs/realtime/{vehiclePositions,tripUpdates}.json
      where each shuttle is, and predicted arrival times at stops (standard GTFS-rt fields)
  * Passio GO buses      POST passiogo.com/mapGetData.php?getBuses=2
      fallback for shuttle positions if the GTFS-rt vehicle feed is empty
  (Passio's static GTFS zip exists too, but its calendars stop in June 2026, so we don't use it.)

MBTA — the free v3 API (api-v3.mbta.com). No key needed (20 requests/min); set
MBTA_API_KEY for 1000/min. Predictions for place-harsq cover the Red Line and the busway.

CLI:   python transit_client.py
"""
from __future__ import annotations

import json
import os
import sys
import time
from datetime import datetime
from typing import Any

import requests

PASSIO_SYSTEM = "831"
PASSIO_MAP_URL = "https://passiogo.com/mapGetData.php"
GTFS_RT_BASE = "https://passio3.com/harvard/passioTransit/gtfs/realtime"
MBTA_URL = "https://api-v3.mbta.com"
MBTA_STOP = "place-harsq"
USER_AGENT = "TheHarvardDaily/1.0 (student dashboard)"
TIMEOUT = 12
MAX_ARRIVALS_PER_STOP_ROUTE = 3
MBTA_MAX_PER_GROUP = 3


class TransitError(RuntimeError):
    """A transit feed couldn't be reached or answered with something unexpected."""


def _get(obj: Any, *keys: str, default: Any = None) -> Any:
    """GTFS-rt JSON can be snake_case or camelCase depending on the encoder. Accept both."""
    if not isinstance(obj, dict):
        return default
    for key in keys:
        if key in obj and obj[key] is not None:
            return obj[key]
    return default


def _num(value: Any) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _epoch(value: Any) -> int | None:
    n = _num(value)
    return int(n) if n and n > 0 else None


def _color(value: Any) -> str:
    s = str(value or "").strip().lstrip("#")
    return f"#{s.upper()}" if len(s) == 6 and all(c in "0123456789abcdefABCDEF" for c in s) else "#A51C30"


def _http(session: requests.Session | None):
    return session or requests


def _passio_post(action: str, body: dict, session=None) -> dict:
    try:
        res = _http(session).post(
            f"{PASSIO_MAP_URL}?{action}=2",
            data={"json": json.dumps(body)},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
        )
        res.raise_for_status()
        data = res.json()
    except (requests.RequestException, ValueError) as exc:
        raise TransitError(f"Couldn't reach the Harvard shuttle tracker: {exc}") from exc
    if not isinstance(data, dict):
        raise TransitError("The Harvard shuttle tracker answered in an unexpected format.")
    return data


# ---------------------------------------------------------------- shuttle map

def parse_shuttle_map(data: dict) -> dict:
    """Passio getStops answer -> {routes: [...], stops: {id: {...}}}."""
    raw_stops = data.get("stops") or {}
    stops: dict[str, dict] = {}
    for s in raw_stops.values() if isinstance(raw_stops, dict) else []:
        sid = str(_get(s, "stopId", "id", default="")).strip()
        lat, lng = _num(_get(s, "latitude")), _num(_get(s, "longitude"))
        if sid and lat is not None and lng is not None:
            stops.setdefault(sid, {"id": sid, "name": str(_get(s, "name", default=sid)).strip(), "lat": lat, "lng": lng})

    group_info = next(iter((data.get("groupRoutes") or {}).values()), {}) if isinstance(data.get("groupRoutes"), dict) else {}
    short_names = data.get("routeShortNames") if isinstance(data.get("routeShortNames"), dict) else {}
    points = data.get("routePoints") if isinstance(data.get("routePoints"), dict) else {}

    routes = []
    for rid, info in (data.get("routes") or {}).items():
        if not isinstance(info, list) or len(info) < 2:
            continue
        rid = str(rid)
        name, color = str(info[0]), _color(info[1])
        # remaining entries are [position, stopId, ...]; keep order, drop the loop's repeated end
        order = [str(e[1]) for e in info[2:] if isinstance(e, list) and len(e) > 1]
        stop_ids = []
        for sid in order:
            if sid in stops and (not stop_ids or stop_ids[-1] != sid):
                stop_ids.append(sid)
        if len(stop_ids) > 1 and stop_ids[0] == stop_ids[-1]:
            stop_ids.pop()

        paths = []
        for segment in points.get(rid) or []:
            line = [[_num(p.get("lat")), _num(p.get("lng"))] for p in segment if isinstance(p, dict)]
            line = [pt for pt in line if pt[0] is not None and pt[1] is not None]
            if len(line) > 1:
                paths.append(line)
        if not paths and len(stop_ids) > 1:  # no drawn line: connect the stops
            paths = [[[stops[s]["lat"], stops[s]["lng"]] for s in stop_ids]]

        group = group_info.get(rid, {}) if isinstance(group_info, dict) else {}
        routes.append({
            "id": rid,
            "group_id": str(_get(group, "routeGroupId", "id", default="")),
            "name": name,
            "short_name": str(short_names.get(rid) or ""),
            "color": color,
            "stops": stop_ids,
            "paths": paths,
        })
    routes.sort(key=lambda r: r["name"])
    used = {s for r in routes for s in r["stops"]}
    return {"routes": routes, "stops": {sid: s for sid, s in stops.items() if sid in used}}


def fetch_shuttle_map(session=None) -> dict:
    return parse_shuttle_map(_passio_post("getStops", {"s0": PASSIO_SYSTEM, "sA": 1}, session))


# ---------------------------------------------------------------- shuttle live

def _route_lookup(shuttle_map: dict) -> dict[str, str]:
    """Realtime feeds may use Passio's route id (48152) or its group id (778). Map both."""
    lookup = {}
    for r in shuttle_map["routes"]:
        lookup[r["id"]] = r["id"]
        if r["group_id"]:
            lookup[r["group_id"]] = r["id"]
    return lookup


def parse_vehicle_positions(feed: dict, routes: dict[str, str]) -> list[dict]:
    vehicles = []
    for entity in _get(feed, "entity", default=[]) or []:
        v = _get(entity, "vehicle")
        pos = _get(v, "position")
        lat, lng = _num(_get(pos, "latitude")), _num(_get(pos, "longitude"))
        if lat is None or lng is None:
            continue
        trip = _get(v, "trip", default={})
        desc = _get(v, "vehicle", default={})
        route = routes.get(str(_get(trip, "route_id", "routeId", default="")))
        vid = str(_get(desc, "id", default="") or _get(entity, "id", default=""))
        vehicles.append({
            "id": vid,
            "label": str(_get(desc, "label", default="") or vid),
            "route_id": route,
            "lat": lat,
            "lng": lng,
            "bearing": _num(_get(pos, "bearing")),
            "stop_id": str(_get(v, "stop_id", "stopId", default="")) or None,
            "updated": _epoch(_get(v, "timestamp")),
        })
    return vehicles


def parse_trip_updates(feed: dict, routes: dict[str, str], now: int) -> list[dict]:
    """Flatten to [{route_id, stop_id, time, vehicle}] for arrivals still in the future."""
    arrivals = []
    for entity in _get(feed, "entity", default=[]) or []:
        tu = _get(entity, "trip_update", "tripUpdate")
        if not tu:
            continue
        trip = _get(tu, "trip", default={})
        route = routes.get(str(_get(trip, "route_id", "routeId", default="")))
        if not route:
            continue
        vehicle = _get(_get(tu, "vehicle", default={}), "label", "id")
        for stu in _get(tu, "stop_time_update", "stopTimeUpdate", default=[]) or []:
            when = _epoch(_get(_get(stu, "arrival", default={}), "time")) or \
                _epoch(_get(_get(stu, "departure", default={}), "time"))
            stop = str(_get(stu, "stop_id", "stopId", default=""))
            if when and stop and when >= now - 30:
                arrivals.append({"route_id": route, "stop_id": stop, "time": when,
                                 "vehicle": str(vehicle) if vehicle else None})
    arrivals.sort(key=lambda a: a["time"])

    # keep the next few per (route, stop)
    kept, counts = [], {}
    for a in arrivals:
        key = (a["route_id"], a["stop_id"])
        if counts.get(key, 0) < MAX_ARRIVALS_PER_STOP_ROUTE:
            counts[key] = counts.get(key, 0) + 1
            kept.append(a)
    return kept


def parse_passio_buses(data: dict, routes: dict[str, str]) -> list[dict]:
    """Fallback positions from Passio GO's getBuses."""
    vehicles = []
    buses = data.get("buses") if isinstance(data, dict) else None
    for group in (buses or {}).values() if isinstance(buses, dict) else []:
        for bus in group if isinstance(group, list) else []:
            if not isinstance(bus, dict) or str(_get(bus, "outOfService", default="0")) in ("1", "true", "True"):
                continue
            lat, lng = _num(_get(bus, "latitude")), _num(_get(bus, "longitude"))
            if lat is None or lng is None:
                continue
            vid = str(_get(bus, "busId", "deviceId", default=""))
            vehicles.append({
                "id": vid,
                "label": str(_get(bus, "busName", "bus", default="") or vid),
                "route_id": routes.get(str(_get(bus, "routeId", default=""))),
                "lat": lat,
                "lng": lng,
                "bearing": _num(_get(bus, "calculatedCourse", "course")),
                "stop_id": None,
                "updated": None,
            })
    return vehicles


def _get_json(url: str, session=None, **kwargs) -> dict:
    try:
        res = _http(session).get(url, headers={"User-Agent": USER_AGENT, **kwargs.pop("headers", {})},
                                 timeout=TIMEOUT, **kwargs)
        res.raise_for_status()
        data = res.json()
    except (requests.RequestException, ValueError) as exc:
        raise TransitError(f"Couldn't reach {url.split('/')[2]}: {exc}") from exc
    if not isinstance(data, dict):
        raise TransitError(f"{url.split('/')[2]} answered in an unexpected format.")
    return data


def fetch_shuttle_live(shuttle_map: dict, session=None) -> dict:
    routes = _route_lookup(shuttle_map)
    now = int(time.time())
    vehicles = parse_vehicle_positions(_get_json(f"{GTFS_RT_BASE}/vehiclePositions.json", session), routes)
    if not vehicles:
        try:
            vehicles = parse_passio_buses(_passio_post("getBuses", {"s0": PASSIO_SYSTEM, "sA": 1}, session), routes)
        except TransitError:
            pass
    arrivals = parse_trip_updates(_get_json(f"{GTFS_RT_BASE}/tripUpdates.json", session), routes, now)
    return {"vehicles": vehicles, "arrivals": arrivals}


# ---------------------------------------------------------------- MBTA

def _iso_epoch(value: Any) -> int | None:
    try:
        return int(datetime.fromisoformat(str(value)).timestamp())
    except (TypeError, ValueError):
        return None


def parse_mbta_predictions(data: dict, now: int) -> list[dict]:
    """MBTA JSON:API -> [{group, route, color, headsign, time, status}], next few per group."""
    included = {(i.get("type"), i.get("id")): i for i in data.get("included") or [] if isinstance(i, dict)}
    rows = []
    for p in data.get("data") or []:
        attrs, rel = p.get("attributes") or {}, p.get("relationships") or {}
        route_id = ((rel.get("route") or {}).get("data") or {}).get("id")
        trip_id = ((rel.get("trip") or {}).get("data") or {}).get("id")
        route = included.get(("route", route_id), {}).get("attributes") or {}
        trip = included.get(("trip", trip_id), {}).get("attributes") or {}
        when = _iso_epoch(attrs.get("arrival_time")) or _iso_epoch(attrs.get("departure_time"))
        if not route_id or not when or when < now - 30:
            continue
        if attrs.get("schedule_relationship") in ("CANCELLED", "SKIPPED"):
            continue
        is_subway = route.get("type") in (0, 1)
        headsign = trip.get("headsign") or ""
        name = route.get("long_name") if is_subway else (route.get("short_name") or route_id)
        rows.append({
            "kind": "subway" if is_subway else "bus",
            "group": f"{name} to {headsign}" if headsign else name,
            "route": name,
            "color": _color(route.get("color")) if route.get("color") else "#DA291C",
            "headsign": headsign,
            "time": when,
            "status": attrs.get("status"),
        })
    rows.sort(key=lambda r: (r["kind"] != "subway", r["time"]))
    kept, counts = [], {}
    for r in rows:
        if counts.get(r["group"], 0) < MBTA_MAX_PER_GROUP:
            counts[r["group"]] = counts.get(r["group"], 0) + 1
            kept.append(r)
    return kept


def fetch_mbta_harvard(session=None) -> list[dict]:
    headers = {"x-api-key": os.environ["MBTA_API_KEY"]} if os.environ.get("MBTA_API_KEY") else {}
    data = _get_json(
        f"{MBTA_URL}/predictions",
        session,
        params={"filter[stop]": MBTA_STOP, "include": "route,trip", "sort": "departure_time"},
        headers=headers,
    )
    return parse_mbta_predictions(data, int(time.time()))


MBTA_STATION = {"id": MBTA_STOP, "name": "Harvard (MBTA)", "lat": 42.373362, "lng": -71.118956}


if __name__ == "__main__":
    try:
        m = fetch_shuttle_map()
        print(f"{len(m['routes'])} shuttle routes, {len(m['stops'])} stops")
        for r in m["routes"]:
            print(f"  {r['name']:<28} {len(r['stops'])} stops, {sum(len(p) for p in r['paths'])} line points")
        live = fetch_shuttle_live(m)
        print(f"{len(live['vehicles'])} shuttles running, {len(live['arrivals'])} predicted arrivals")
        mbta = fetch_mbta_harvard()
        print(f"{len(mbta)} MBTA predictions at Harvard")
        for p in mbta[:10]:
            print(f"  {p['group']:<40} {datetime.fromtimestamp(p['time']):%H:%M}")
    except TransitError as exc:
        sys.exit(str(exc))
