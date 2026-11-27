"""Run with:  pytest -q"""
import json
from datetime import date
from pathlib import Path

import pytest

import huds_client as hc

SAMPLE = Path(__file__).with_name("sample_recipes.json")
DAY = date(2026, 11, 30)


@pytest.fixture
def rows():
    return hc._as_list(json.loads(SAMPLE.read_text()))


@pytest.fixture
def menu(rows):
    return hc.build_daily_menu(hc.parse_items(rows), DAY)


# ---------------------------------------------------------------- parsing

def test_parse_documented_fields(rows):
    items = hc.parse_items(rows)
    tikka = next(i for i in items if i.name == "Chicken Tikka Masala")
    assert tikka.location == "Annenberg Hall"
    assert tikka.meal == "Lunch"                 # "Lunch Menu" -> "Lunch"
    assert tikka.serve_date == DAY
    assert tikka.allergens == ("Milk",)
    assert tikka.tags == ("halal",)


def test_malformed_rows_are_skipped(rows):
    assert len(hc.parse_items(rows)) == len(rows) - 1


def test_vegan_implies_vegetarian():
    assert hc._tags_for("Vegan", "Chana Masala") == ("vegan", "vegetarian")
    assert hc._tags_for("", "Vegan Mapo Tofu") == ("vegan", "vegetarian")


@pytest.mark.parametrize("raw", ["11/30/2026", "2026-11-30", "2026-11-30T00:00:00", "11/30/2026 12:00:00 AM"])
def test_serve_date_formats(raw):
    assert hc.parse_serve_date(raw) == DAY


# ---------------------------------------------------------------- filtering & grouping

def _all_names(menu):
    return {
        item["name"]
        for hall in menu["halls"] for meal in hall["meals"]
        for station in meal["stations"] for item in station["items"]
    }


def test_staples_hidden_brain_break_kept(menu):
    names = _all_names(menu)
    assert "Cheerios" not in names and "Mixed Greens" not in names and "Turkey Sandwich Station" not in names
    assert "Chocolate Chip Cookies" in names
    assert menu["hidden_staples"] > 0


def test_other_dates_and_grad_halls_dropped(menu):
    names = _all_names(menu)
    assert "Lemon Herb Chicken" not in names      # served 12/01
    assert "Grain Bowl" not in names              # Lehman Hall isn't undergrad
    assert menu["skipped_other_dates"] == 1


def test_identical_house_menus_collapse(menu):
    houses = next(h for h in menu["halls"] if h["name"] == "Upperclass Houses")
    assert houses["locations"] == ["Adams House", "Cabot and Pforzheimer House"]
    assert [h["name"] for h in menu["halls"]][0] == "Annenberg Hall"
    assert any(h["name"] == "Quincy House" for h in menu["halls"])


def test_frequency_overrides_keywords(rows):
    tikka = next(i for i in hc.parse_items(rows) if i.name == "Chicken Tikka Masala")
    assert hc.is_staple(tikka, frequency=0.95) is True
    assert hc.is_staple(tikka, frequency=0.10) is False


def test_menu_is_json_serializable(menu):
    json.dumps(menu)


# ---------------------------------------------------------------- HTTP client (no network)

class FakeResponse:
    def __init__(self, status=200, payload=None, text=None):
        self.status_code = status
        self.ok = 200 <= status < 400
        self._payload = payload
        self.text = text if text is not None else json.dumps(payload)

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class FakeSession:
    def __init__(self, response):
        self.response = response
        self.headers = {}
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        return self.response


def test_key_goes_in_header_and_date_is_formatted():
    session = FakeSession(FakeResponse(payload=[]))
    client = hc.HUDSClient(api_key="abc123", session=session)
    client.get_recipes(on=DAY, location_id="30")
    url, params, _ = session.calls[0]
    assert session.headers["X-Api-Key"] == "abc123"
    assert url.endswith("/recipes")
    assert params == {"date": "11/30/2026", "locationId": "30"}
    assert "abc123" not in str(params)


def test_403_raises_auth_error():
    client = hc.HUDSClient(api_key="bad", session=FakeSession(FakeResponse(status=403, text="Forbidden")))
    with pytest.raises(hc.HUDSAuthError):
        client.get_locations()


def test_non_json_raises():
    client = hc.HUDSClient(api_key="k", session=FakeSession(FakeResponse(status=200, text="<html>")))
    with pytest.raises(hc.HUDSError):
        client.get_locations()


def test_wrapped_payload_is_unwrapped():
    client = hc.HUDSClient(api_key="k", session=FakeSession(FakeResponse(payload={"data": [{"a": 1}]})))
    assert client.get_locations() == [{"a": 1}]


def test_missing_key_raises(monkeypatch):
    monkeypatch.delenv("HUDS_API_KEY", raising=False)
    with pytest.raises(hc.HUDSAuthError):
        hc.HUDSClient()
