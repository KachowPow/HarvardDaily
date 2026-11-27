import transit_client as tc

NOW = 1_800_000_000

PASSIO_STOPS = {
    "stops": {
        "ID1": {"stopId": "1", "name": "SEC", "latitude": 42.36, "longitude": -71.12},
        "ID2": {"stopId": "2", "name": "Harvard Square", "latitude": 42.37, "longitude": -71.11},
        "ID3": {"stopId": "3", "name": "Unused", "latitude": 42.0, "longitude": -71.0},
        "ID4": {"stopId": "4", "name": "No coords"},
    },
    "routes": {
        "100": ["Allston Loop", "#a50606", ["1", "1", 0], ["2", "2", 0], ["3", "1", 0]],
        "200": ["No line drawn", "nonsense", ["1", "2", 0], ["2", "1", 0]],
    },
    "routePoints": {"100": [[{"lat": "42.36", "lng": "-71.12"}, {"lat": "42.37", "lng": "-71.11"}]]},
    "groupRoutes": {"831": {"100": {"routeGroupId": "778"}}},
    "routeShortNames": {"100": "AL"},
}


def shuttle_map():
    return tc.parse_shuttle_map(PASSIO_STOPS)


def test_shuttle_map_routes_stops_and_lines():
    m = shuttle_map()
    al = next(r for r in m["routes"] if r["id"] == "100")
    assert al["name"] == "Allston Loop" and al["short_name"] == "AL" and al["group_id"] == "778"
    assert al["color"] == "#A50606"
    assert al["stops"] == ["1", "2"]  # loop's repeated first stop dropped
    assert al["paths"] == [[[42.36, -71.12], [42.37, -71.11]]]
    assert set(m["stops"]) == {"1", "2"}  # unused / coordinate-less stops dropped


def test_route_without_points_connects_its_stops_and_gets_a_safe_color():
    r = next(r for r in shuttle_map()["routes"] if r["id"] == "200")
    assert r["paths"] == [[[42.37, -71.11], [42.36, -71.12]]]  # follows its stop order: 2, then 1
    assert r["color"] == "#A51C30"


def test_vehicle_positions_accept_snake_and_camel_case_and_group_ids():
    lookup = tc._route_lookup(shuttle_map())
    feed = {"entity": [
        {"id": "e1", "vehicle": {"trip": {"route_id": "778"}, "vehicle": {"id": "v1", "label": "Bus 12"},
                                 "position": {"latitude": 42.37, "longitude": -71.11, "bearing": 90},
                                 "stop_id": "2", "timestamp": "1800000000"}},
        {"id": "e2", "vehicle": {"trip": {"routeId": "100"}, "vehicle": {"id": "v2"},
                                 "position": {"latitude": "42.36", "longitude": "-71.12"}, "stopId": "1"}},
        {"id": "e3", "vehicle": {"position": {}}},
    ]}
    v = tc.parse_vehicle_positions(feed, lookup)
    assert [(x["id"], x["label"], x["route_id"], x["stop_id"]) for x in v] == [
        ("v1", "Bus 12", "100", "2"), ("v2", "v2", "100", "1")]
    assert v[0]["updated"] == NOW and v[0]["bearing"] == 90


def test_trip_updates_keep_future_arrivals_sorted_and_capped():
    lookup = tc._route_lookup(shuttle_map())
    updates = [{"stop_id": "2", "arrival": {"time": str(NOW + 60 * i)}} for i in (5, 1, 3, 4, 2)]
    feed = {"entity": [
        {"trip_update": {"trip": {"route_id": "778"}, "vehicle": {"label": "Bus 12"},
                         "stop_time_update": updates + [{"stop_id": "1", "departure": {"time": NOW - 600}}]}},
        {"tripUpdate": {"trip": {"routeId": "999"}, "stopTimeUpdate": [{"stopId": "1", "arrival": {"time": NOW}}]}},
    ]}
    a = tc.parse_trip_updates(feed, lookup, NOW)
    assert [x["time"] - NOW for x in a] == [60, 120, 180]  # sorted, capped at 3, past and unknown-route dropped
    assert all(x["route_id"] == "100" and x["stop_id"] == "2" and x["vehicle"] == "Bus 12" for x in a)


def test_passio_bus_fallback():
    lookup = tc._route_lookup(shuttle_map())
    data = {"buses": {"831": [
        {"busId": 7, "busName": "Shuttle 7", "routeId": "100", "latitude": "42.37", "longitude": "-71.11",
         "calculatedCourse": "180", "outOfService": 0},
        {"busId": 8, "routeId": "100", "latitude": "42.37", "longitude": "-71.11", "outOfService": 1},
    ]}}
    assert [(b["label"], b["route_id"], b["bearing"]) for b in tc.parse_passio_buses(data, lookup)] == [
        ("Shuttle 7", "100", 180.0)]
    assert tc.parse_passio_buses({"buses": {"-1": [{"-1": []}]}}, lookup) == []


def test_mbta_predictions_grouped_and_subway_first():
    def pred(route, trip, minutes, status=None, rel=None):
        return {"attributes": {"arrival_time": None if minutes is None else
                               tc.datetime.fromtimestamp(NOW + minutes * 60).astimezone().isoformat(),
                               "departure_time": None, "status": status, "schedule_relationship": rel},
                "relationships": {"route": {"data": {"id": route}}, "trip": {"data": {"id": trip}}}}
    data = {
        "data": [pred("1", "t1", 2), pred("Red", "t2", 4), pred("Red", "t3", 9), pred("Red", "t2", 1, rel="CANCELLED"),
                 pred("Red", "t2", None), pred("Red", "t2", -10)],
        "included": [
            {"type": "route", "id": "Red", "attributes": {"type": 1, "long_name": "Red Line", "color": "DA291C"}},
            {"type": "route", "id": "1", "attributes": {"type": 3, "short_name": "1", "color": "FFC72C"}},
            {"type": "trip", "id": "t1", "attributes": {"headsign": "Nubian"}},
            {"type": "trip", "id": "t2", "attributes": {"headsign": "Alewife"}},
            {"type": "trip", "id": "t3", "attributes": {"headsign": "Ashmont"}},
        ],
    }
    rows = tc.parse_mbta_predictions(data, NOW)
    assert [(r["kind"], r["group"], (r["time"] - NOW) // 60) for r in rows] == [
        ("subway", "Red Line to Alewife", 4),
        ("subway", "Red Line to Ashmont", 9),
        ("bus", "1 to Nubian", 2),
    ]
    assert rows[0]["color"] == "#DA291C"
