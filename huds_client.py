"""
HUDS (Harvard University Dining Services) API client.

Data source: HUIT's Dining API v3, published on the Harvard API Portal
(https://portal.apis.huit.harvard.edu/docs/ats-dining/1/overview).

    Base URL : https://go.apis.huit.harvard.edu/ats/dining/v3
    Auth     : API key in the  X-Api-Key  header (keys in the query string are blocked)
    Endpoints: GET /locations
               GET /events?locationId=05
               GET /recipes?date=...&locationId=...
               GET /recipes/{id}

Usage (CLI):
    export HUDS_API_KEY=your-key
    python huds_client.py locations                 # list dining locations + ids
    python huds_client.py today                     # today's rotating items, staples hidden
    python huds_client.py today --date 2026-11-30 --json data/today.json
    python huds_client.py today --raw data/raw.json # dump the untouched API response
    python huds_client.py today --sample sample_recipes.json   # offline, no key needed

Usage (library):
    from huds_client import HUDSClient, fetch_daily_menu
    menu = fetch_daily_menu(HUDSClient(), date.today())
"""

#Code below is AI generated 
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
from collections import OrderedDict
from dataclasses import dataclass
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Iterable
from zoneinfo import ZoneInfo

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

log = logging.getLogger("huds")

# --------------------------------------------------------------------------- config

BASE_URL = os.environ.get("HUDS_BASE_URL", "https://go.apis.huit.harvard.edu/ats/dining/v3")
EASTERN = ZoneInfo("America/New_York")

# Format the API expects for the ?date= parameter. FoodPro (the system behind the
# API) uses M/D/YYYY in its own URLs, so that's the default. If your first
# `--raw` pull shows a different Serve_Date format, change this env var.
DATE_PARAM_FORMAT = os.environ.get("HUDS_DATE_FORMAT", "%m/%d/%Y")

# Location names containing any of these count as undergraduate dining halls.
UNDERGRAD_KEYWORDS = (
    "annenberg", "adams", "cabot", "currier", "dunster", "eliot", "kirkland",
    "leverett", "lowell", "mather", "pforzheimer", "quincy", "winthrop",
)

# Menu categories that are served every day. Matched as case-insensitive
# substrings of Menu_Category_Name. Tune this after your first real pull —
# and once you have a few weeks of data in SQLite, frequency beats keywords.
STAPLE_CATEGORY_KEYWORDS = (
    "salad bar", "deli", "cereal", "bagel", "bread", "toast", "fresh fruit",
    "whole fruit", "yogurt", "condiment", "dressing", "topping", "spread",
    "beverage", "peanut butter", "jams", "hot cereal", "waffle bar",
)

# Raw label text -> normalized dietary tag. Labels come from Recipe_Print_As_Character
# (and, as a fallback, the recipe name). Verify against real data and extend.
TAG_PATTERNS: dict[str, tuple[str, ...]] = {
    "vegan": ("vegan", "vgn"),
    "vegetarian": ("vegetarian", "vgt"),
    "halal": ("halal",),
    "gluten-free": ("gluten free", "gluten-free", "gf"),
    "local": ("local",),
}


# --------------------------------------------------------------------------- errors
#Asked Claude to include these for us
class HUDSError(RuntimeError):
    """Something went wrong talking to the Dining API."""


class HUDSAuthError(HUDSError):
    """Missing, invalid, or not-yet-approved API key."""


# --------------------------------------------------------------------------- model

@dataclass(frozen=True)
class MenuItem:
    recipe_id: str
    name: str
    location_id: str
    location: str
    meal: str
    meal_number: int
    category: str
    serve_date: date | None
    allergens: tuple[str, ...] = ()
    tags: tuple[str, ...] = ()
    calories: str = ""
    serving_size: str = ""

    def to_dict(self) -> dict[str, Any]:
        """Compact form for the frontend."""
        return {
            "id": self.recipe_id,
            "name": self.name,
            "allergens": list(self.allergens),
            "tags": list(self.tags),
            "calories": self.calories,
            "serving_size": self.serving_size,
        }


# --------------------------------------------------------------------------- HTTP client

def _make_session() -> requests.Session:
    """Session with connection pooling and polite retries on flaky/ratelimited responses."""
    retry = Retry(
        total=3,
        backoff_factor=1.0,                       # 1s, 2s, 4s
        status_forcelist=(429, 500, 502, 503, 504),
        allowed_methods=frozenset({"GET"}),
        respect_retry_after_header=True,
        raise_on_status=False,                    # hand the final response back to us
    )
    session = requests.Session()
    session.mount("https://", HTTPAdapter(max_retries=retry))
    return session


class HUDSClient:
    def __init__(
        self,
        api_key: str | None = None,
        base_url: str = BASE_URL,
        timeout: float = 15.0,
        session: requests.Session | None = None,
    ) -> None:
        self.api_key = api_key or os.environ.get("HUDS_API_KEY", "")
        if not self.api_key:
            raise HUDSAuthError(
                "No API key. Set HUDS_API_KEY (get one at portal.apis.huit.harvard.edu: "
                "sign in with HarvardKey, register an app, request access to the Dining API)."
            )
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.session = session or _make_session()
        self.session.headers.update({
            "X-Api-Key": self.api_key,            # header only — query-string keys are rejected
            "Accept": "application/json",
            "User-Agent": "harvard-daily-dashboard/0.1",
        })

    # -- low level

    def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        url = f"{self.base_url}/{path.lstrip('/')}"
        try:
            resp = self.session.get(url, params=params, timeout=self.timeout)
        except requests.RequestException as exc:
            raise HUDSError(f"Network error calling {url}: {exc}") from exc

        if resp.status_code in (401, 403):
            raise HUDSAuthError(
                f"HTTP {resp.status_code} from {url}. Check that HUDS_API_KEY is your app's "
                "Client ID and that the Dining API access request for your app was approved."
            )
        if not resp.ok:
            raise HUDSError(f"HTTP {resp.status_code} from {url}: {resp.text[:300]}")
        try:
            return resp.json()
        except ValueError as exc:
            raise HUDSError(f"Expected JSON from {url}, got: {resp.text[:300]!r}") from exc

    # -- endpoints

    def get_locations(self) -> list[dict[str, Any]]:
        return _as_list(self._get("locations"))

    def get_events(self, location_id: str | None = None) -> list[dict[str, Any]]:
        params = {"locationId": location_id} if location_id else None
        return _as_list(self._get("events", params))

    def get_recipes(self, on: date | None = None, location_id: str | None = None) -> list[dict[str, Any]]:
        params: dict[str, str] = {}
        if on is not None:
            params["date"] = on.strftime(DATE_PARAM_FORMAT)
        if location_id:
            params["locationId"] = location_id
        return _as_list(self._get("recipes", params or None))

    def get_recipe(self, recipe_id: str) -> dict[str, Any]:
        data = self._get(f"recipes/{recipe_id}")
        return data[0] if isinstance(data, list) and data else data


def _as_list(payload: Any) -> list[dict[str, Any]]:
    """Accept a bare JSON array or a common wrapper like {"data": [...]}."""
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict):
        for key in ("data", "results", "items", "recipes", "locations", "events"):
            if isinstance(payload.get(key), list):
                return payload[key]
        return [payload]
    raise HUDSError(f"Unexpected JSON shape: {type(payload).__name__}")


# --------------------------------------------------------------------------- parsing

def _clean(value: Any) -> str:
    return str(value).strip() if value is not None else ""


_DATE_FORMATS = ("%m/%d/%Y", "%Y-%m-%d", "%m/%d/%Y %H:%M:%S", "%m/%d/%Y %I:%M:%S %p",
                 "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S")


def parse_serve_date(raw: Any) -> date | None:
    text = _clean(raw)
    if not text:
        return None
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    try:  # ISO with timezone / fractional seconds
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        log.debug("Unrecognized Serve_Date %r", text)
        return None


def _normalize_meal(name: str) -> str:
    meal = re.sub(r"\s*menu\s*$", "", name, flags=re.IGNORECASE).strip()
    return meal.title() if meal.isupper() else meal


def _split_list(raw: str) -> tuple[str, ...]:
    parts = (p.strip() for p in re.split(r"[,;|]", raw))
    return tuple(p for p in parts if p and p.lower() not in {"none", "n/a", "null"})


def _tags_for(labels: str, name: str) -> tuple[str, ...]:
    text = f"{labels} {name}".lower()
    tokens = set(re.split(r"[^a-z]+", text))
    tags = {
        tag
        for tag, needles in TAG_PATTERNS.items()
        if any((n in text) if " " in n or "-" in n else (n in tokens) for n in needles)
    }
    if "vegan" in tags:
        tags.add("vegetarian")
    return tuple(sorted(tags))


def _int(value: Any, default: int = 99) -> int:
    try:
        return int(float(_clean(value)))
    except ValueError:
        return default


def parse_item(row: dict[str, Any]) -> MenuItem | None:
    """Turn one /recipes row (documented PascalCase_With_Underscores fields) into a MenuItem."""
    name = _clean(row.get("Recipe_Name"))
    if not name:
        return None
    return MenuItem(
        recipe_id=_clean(row.get("Recipe_Number")),
        name=name,
        location_id=_clean(row.get("Location_Number")),
        location=_clean(row.get("Location_Name")) or "Unknown location",
        meal=_normalize_meal(_clean(row.get("Meal_Name"))) or "Other",
        meal_number=_int(row.get("Meal_Number")),
        category=_clean(row.get("Menu_Category_Name")) or "Other",
        serve_date=parse_serve_date(row.get("Serve_Date")),
        allergens=_split_list(_clean(row.get("Allergens"))),
        tags=_tags_for(_clean(row.get("Recipe_Print_As_Character")), name),
        calories=_clean(row.get("Calories")),
        serving_size=_clean(row.get("Serving_Size")),
    )


def parse_items(rows: Iterable[dict[str, Any]]) -> list[MenuItem]:
    items, skipped = [], 0
    for row in rows:
        item = parse_item(row) if isinstance(row, dict) else None
        if item is None:
            skipped += 1
        else:
            items.append(item)
    if skipped:
        log.warning("Skipped %d malformed row(s)", skipped)
    return items


# --------------------------------------------------------------------------- filtering & grouping

def is_staple(item: MenuItem, frequency: float | None = None, threshold: float = 0.8) -> bool:
    """
    True for everyday items (salad bar, deli, cereal...). Brain Break is never a staple.

    `frequency` = share of recent days this recipe appeared at this hall. Pass it in once
    you're tracking history in SQLite; it overrides the keyword list.
    """
    if "brain break" in item.meal.lower():
        return False
    if frequency is not None:
        return frequency >= threshold
    category = item.category.lower()
    return any(k in category for k in STAPLE_CATEGORY_KEYWORDS)


def is_undergrad(location_name: str) -> bool:
    lowered = location_name.lower()
    return any(k in lowered for k in UNDERGRAD_KEYWORDS)


def build_daily_menu(
    items: Iterable[MenuItem],
    on: date,
    *,
    include_staples: bool = False,
    undergrad_only: bool = True,
) -> dict[str, Any]:
    """
    Group items into halls -> meals -> stations, ready to serialize for the frontend.

    Houses that serve an identical menu (HUDS runs most houses off one menu) are
    collapsed into a single "hall" listing every location that shares it.
    """

    # This function was written by us
    kept: list[MenuItem] = []
    hidden = other_dates = 0
    for item in items:
        if item.serve_date is not None and item.serve_date != on:
            other_dates += 1
            continue
        if undergrad_only and not is_undergrad(item.location):
            continue
        if not include_staples and is_staple(item):
            hidden += 1
            continue
        kept.append(item)

    # location -> items, then group locations by an identical-menu signature
    by_location: "OrderedDict[str, list[MenuItem]]" = OrderedDict()
    for item in kept:
        by_location.setdefault(item.location, []).append(item)

    by_signature: "OrderedDict[frozenset, list[str]]" = OrderedDict()
    for location, loc_items in by_location.items():
        signature = frozenset((i.meal, i.category, i.name) for i in loc_items)
        by_signature.setdefault(signature, []).append(location)

    halls = []
    for locations in by_signature.values():
        locations = sorted(locations)
        halls.append({
            "name": _hall_name(locations),
            "locations": locations,
            "meals": _group_meals(by_location[locations[0]]),
        })
    halls.sort(key=_hall_sort_key)

    return {
        "date": on.isoformat(),
        "generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "source": "HUDS Dining API v3 (HUIT)",
        "halls": halls,
        "hidden_staples": hidden,
        "skipped_other_dates": other_dates,
    }


def _hall_name(locations: list[str]) -> str:
    if len(locations) == 1:
        return locations[0]
    if any("annenberg" in loc.lower() for loc in locations):
        return "Annenberg + " + ", ".join(locations)
    return "Upperclass Houses"


def _hall_sort_key(hall: dict[str, Any]) -> tuple[int, str]:
    name = hall["name"].lower()
    if name.startswith("annenberg"):
        return (0, name)
    if len(hall["locations"]) > 1:
        return (1, name)
    return (2, name)


def _group_meals(items: list[MenuItem]) -> list[dict[str, Any]]:
    meals: "OrderedDict[str, dict[str, Any]]" = OrderedDict()
    for item in sorted(items, key=lambda i: i.meal_number):
        meal = meals.setdefault(item.meal, {"meal": item.meal, "stations": OrderedDict()})
        station = meal["stations"].setdefault(item.category, [])
        if item.name not in {i["name"] for i in station}:
            station.append(item.to_dict())
    return [
        {"meal": m["meal"], "stations": [{"category": c, "items": its} for c, its in m["stations"].items()]}
        for m in meals.values()
    ]


def fetch_daily_menu(client: HUDSClient, on: date | None = None, **kwargs: Any) -> dict[str, Any]:
    """One call: fetch every location's recipes for `on` and build the grouped menu."""
    on = on or today_eastern()
    rows = client.get_recipes(on=on)
    return build_daily_menu(parse_items(rows), on, **kwargs)


def today_eastern() -> date:
    return datetime.now(EASTERN).date()


# --------------------------------------------------------------------------- CLI

def _print_menu(menu: dict[str, Any]) -> None:
    print(f"\nHUDS menus for {menu['date']}  "
          f"({menu['hidden_staples']} staple items hidden)\n")
    if not menu["halls"]:
        print("  No undergraduate menu items found for this date.")
    for hall in menu["halls"]:
        print(hall["name"])
        if len(hall["locations"]) > 1:
            print("  (" + ", ".join(hall["locations"]) + ")")
        for meal in hall["meals"]:
            print(f"  {meal['meal']}")
            for station in meal["stations"]:
                names = ", ".join(
                    i["name"] + (f" [{', '.join(i['tags'])}]" if i["tags"] else "")
                    for i in station["items"]
                )
                print(f"    {station['category']}: {names}")
        print()


def _load_sample(path: str) -> list[dict[str, Any]]:
    with open(path, encoding="utf-8") as fh:
        return _as_list(json.load(fh))


def _write_json(path: str, data: Any) -> None:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False, default=str), encoding="utf-8")
    print(f"Wrote {out}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Fetch Harvard dining menus from the HUDS API.")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("locations", help="List dining locations and their ids")

    today = sub.add_parser("today", help="Rotating menu items for one day")
    today.add_argument("--date", type=date.fromisoformat, help="YYYY-MM-DD (default: today, Eastern)")
    today.add_argument("--include-staples", action="store_true", help="Keep salad bar, deli, cereal...")
    today.add_argument("--all-locations", action="store_true", help="Include grad halls and cafes")
    today.add_argument("--json", metavar="PATH", help="Write grouped menu JSON here")
    today.add_argument("--raw", metavar="PATH", help="Write the untouched API response here")
    today.add_argument("--sample", metavar="PATH", help="Read rows from a local JSON file instead of the API")

    parser.add_argument("-v", "--verbose", action="store_true")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.DEBUG if args.verbose else logging.INFO, format="%(levelname)s %(message)s")

    try:
        if args.command == "locations":
            for loc in HUDSClient().get_locations():
                print(json.dumps(loc, ensure_ascii=False))
            return 0

        if args.sample:
            rows = _load_sample(args.sample)
            on = args.date or next(
                (d for d in (parse_serve_date(r.get("Serve_Date")) for r in rows) if d), today_eastern()
            )
        else:
            on = args.date or today_eastern()
            rows = HUDSClient().get_recipes(on=on)

        if args.raw:
            _write_json(args.raw, rows)

        menu = build_daily_menu(
            parse_items(rows), on,
            include_staples=args.include_staples,
            undergrad_only=not args.all_locations,
        )
        _print_menu(menu)
        if args.json:
            _write_json(args.json, menu)
        return 0

    except HUDSError as exc:
        log.error("%s", exc)
        return 1


if __name__ == "__main__":
    sys.exit(main())
