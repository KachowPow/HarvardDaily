"""
This week's campus events from the Harvard Gazette Events Calendar.

The calendar at news.harvard.edu/gazette/harvard-events/events-calendar/ is a Trumba
calendar named "gazette". Trumba publishes every calendar as a JSON feed, so we read
that instead of scraping the page:

    https://www.trumba.com/calendars/gazette.json?startdate=YYYYMMDD&days=7

Museum exhibitions show up once per day they're open, so a week can hold 80+ copies of
~20 exhibitions. We pull those (and anything else that repeats daily) out into a
separate, de-duplicated "ongoing" list.

CLI:   python events_client.py
"""

#Code below is AI generated 
from __future__ import annotations

import html
import json
import re
import sys
from datetime import date, datetime, timedelta
from urllib.parse import urlparse

import requests

FEED_URL = "https://www.trumba.com/calendars/gazette.json"
CALENDAR_URL = "https://news.harvard.edu/gazette/harvard-events/events-calendar/"
USER_AGENT = "TheHarvardDaily/1.0 (student dashboard)"
TIMEOUT = 20
SUMMARY_CHARS = 240


class EventsError(RuntimeError):
    """The calendar feed couldn't be reached or answered with something unexpected."""


# ---------------------------------------------------------------- text cleanup

def _text(raw: object) -> str:
    """Trumba fields are HTML. Turn them into plain text, keeping <br> as line breaks."""
    if not isinstance(raw, str):
        return ""
    s = re.sub(r"<br\s*/?>", "\n", raw, flags=re.I)
    s = re.sub(r"</p\s*>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", "", s)
    s = html.unescape(s).replace("\xa0", " ")
    lines = [re.sub(r"[ \t]+", " ", line).strip() for line in s.split("\n")]
    return "\n".join(line for line in lines if line)


def _summary(raw: object, limit: int = SUMMARY_CHARS) -> str:
    s = " ".join(_text(raw).split())
    if len(s) <= limit:
        return s
    cut = s[:limit].rsplit(" ", 1)[0].rstrip(",;:.-—")
    return cut + "…"


def _safe_url(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    url = html.unescape(raw.strip())
    return url if urlparse(url).scheme in ("http", "https") else None


def _first_href(raw: object) -> str | None:
    """webLink is an <a> tag; pull out its href."""
    if not isinstance(raw, str):
        return None
    m = re.search(r'href="([^"]+)"', raw)
    return _safe_url(m.group(1)) if m else _safe_url(raw)


def _custom(row: dict, label: str) -> str:
    for field in row.get("customFields") or []:
        if isinstance(field, dict) and field.get("label") == label:
            return _text(field.get("value"))
    return ""


def _parse_dt(raw: object) -> datetime | None:
    try:
        return datetime.fromisoformat(str(raw))
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- parsing

def parse_event(row: dict) -> dict | None:
    """One feed row -> a flat dict for the frontend, or None if it's unusable."""
    if not isinstance(row, dict):
        return None
    title = _text(row.get("title")).replace("\n", " ")
    start = _parse_dt(row.get("startDateTime"))
    if not title or not start:
        return None
    end = _parse_dt(row.get("endDateTime"))
    categories = [c.strip() for c in _custom(row, "Gazette Classification").split(",") if c.strip()]
    image = row.get("eventImage") if isinstance(row.get("eventImage"), dict) else {}

    return {
        "id": str(row.get("eventID") or ""),
        "title": title,
        "start": start.isoformat(),
        "end": end.isoformat() if end else None,
        "all_day": bool(row.get("allDay")),
        "canceled": bool(row.get("canceled")),
        "location": _text(row.get("location")),
        "location_type": _text(row.get("locationType")),   # In-Person / Online / Hybrid
        "categories": categories,
        "sponsor": _custom(row, "Organization/Sponsor") or _custom(row, "Sponsor"),
        "cost": _custom(row, "Cost"),
        "harvard_key": _custom(row, "Harvard Key Required").lower() == "yes",
        "summary": _summary(row.get("description")),
        "image": _safe_url(image.get("url")),
        "url": _safe_url(row.get("permaLinkUrl")) or CALENDAR_URL,
        "more_info": _first_href(row.get("webLink")),
    }


REPEAT_DAYS = 3  # something on this many days of the week counts as ongoing, not an event


def _key(event: dict) -> tuple[str, str]:
    return event["title"].lower(), event["location"].lower()


def build_week(rows: list, start: date, days: int = 7) -> dict:
    """
    Group feed rows into {days: [{date, events}], ongoing: [...]}.

    "Ongoing" = exhibitions, anything that began before this week, and anything that
    repeats on REPEAT_DAYS or more days (e.g. a museum quiz that runs daily). Each is
    listed once instead of once per day.
    """
    end = start + timedelta(days=days - 1)
    events = [e for e in (parse_event(r) for r in (rows if isinstance(rows, list) else [])) if e and not e["canceled"]]

    #Function written by us and helped by Claude
    days_seen: dict[tuple[str, str], set[str]] = {}
    for e in events:
        days_seen.setdefault(_key(e), set()).add(e["start"][:10])
    #Function written by us and helped by Claude
    def is_ongoing(e: dict) -> bool:
        return ("Exhibitions" in e["categories"]
                or date.fromisoformat(e["start"][:10]) < start
                or len(days_seen[_key(e)]) >= REPEAT_DAYS)

    by_day: dict[str, list[dict]] = {(start + timedelta(days=i)).isoformat(): [] for i in range(days)}
    ongoing: dict[tuple[str, str], dict] = {}
    for e in events:
        if is_ongoing(e):
            ongoing.setdefault(_key(e), e)
        elif e["start"][:10] in by_day:
            by_day[e["start"][:10]].append(e)

    for day_events in by_day.values():
        day_events.sort(key=lambda e: (not e["all_day"], e["start"], e["title"]))

    return {
        "start": start.isoformat(),
        "end": end.isoformat(),
        "days": [{"date": d, "events": evs} for d, evs in by_day.items()],
        "ongoing": sorted(ongoing.values(), key=lambda e: e["title"].lower()),
        "calendar_url": CALENDAR_URL,
    }


# ---------------------------------------------------------------- network

def fetch_week(start: date, days: int = 7, session: requests.Session | None = None) -> dict:
    http = session or requests
    try:
        res = http.get(
            FEED_URL,
            params={"startdate": start.strftime("%Y%m%d"), "days": days},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
        )
        res.raise_for_status()
        rows = res.json()
    except (requests.RequestException, ValueError) as exc:
        raise EventsError(f"Couldn't reach the Gazette events calendar: {exc}") from exc
    if not isinstance(rows, list):
        raise EventsError("The Gazette events calendar answered in an unexpected format.")
    return build_week(rows, start, days)


if __name__ == "__main__":
    try:
        week = fetch_week(date.today())
    except EventsError as exc:
        sys.exit(str(exc))
    for day in week["days"]:
        print(day["date"])
        for e in day["events"]:
            print(f"  {e['start'][11:16]}  {e['title']}")
    print(f"\n{len(week['ongoing'])} ongoing exhibitions and daily events")
    if "--json" in sys.argv:
        print(json.dumps(week, indent=2, ensure_ascii=False))
