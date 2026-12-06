"""
Opening hours: Harvard libraries (LibCal) and the MAC + Hemenway gyms (Harvard Recreation).

Libraries — Harvard Library's hours live in Springshare LibCal (institution 4167). Its
public widget feed returns every location for whole weeks:
    https://libcal.library.harvard.edu/api_hours_grid.php?iid=4167&format=json&weeks=2
Locations are "library" or "department" (a desk/reading room inside a library).

Gyms — Harvard Recreation posts gym hours as a hand-written page:
    https://recreation.gocrimson.com/sports/2021/5/14/facility-hours.aspx
Each gym has "Academic Year Hours" by weekday plus dated exceptions ("Thursday,
November 26 and Friday, November 27 - CLOSED"). We parse both and work out each day.
If the wording ever changes so nothing parses, the page shows the posted text instead.

CLI:   python hours_client.py
"""
from __future__ import annotations

import html
import re
import sys
from datetime import date, timedelta

import requests

LIBCAL_URL = "https://libcal.library.harvard.edu/api_hours_grid.php"
LIBCAL_IID = "4167"
LIBRARY_HOURS_PAGE = "https://library.harvard.edu/libraries"
REC_HOURS_URL = "https://recreation.gocrimson.com/sports/2021/5/14/facility-hours.aspx"
USER_AGENT = "TheHarvardDaily/1.0 (student dashboard)"
TIMEOUT = 20
DAYS = 7

#Code below is AI generated

# Shown first, in this order — the libraries most undergrads use.
FEATURED_LIBRARIES = ("Lamont Library", "Widener Library", "Cabot Science Library",
                      "Science and Engineering Complex (SEC) Library")

GYMS = (
    {"key": "mac", "name": "Malkin Athletic Center (MAC)", "heading": "Malkin Athletic Center"},
    {"key": "hemenway", "name": "Hemenway Gymnasium", "heading": "Hemenway Gymnasium"},
)
# Lines that start another facility's section on the Recreation page.
SECTION_ENDS = ("Malkin Athletic Center", "Hemenway Gymnasium", "Quadrangle Recreational", "Murr ",
                "Back to facility list", "Tennis and squash", "Climbing", "Track", "Skating", "Pool hours")

WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i for i, m in enumerate(
    ["january", "february", "march", "april", "may", "june", "july", "august",
     "september", "october", "november", "december"], start=1)}


class HoursError(RuntimeError):
    """An hours source couldn't be reached or answered with something unexpected."""


def _get(url: str, session=None, **kwargs) -> requests.Response:
    try:
        res = (session or requests).get(url, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT, **kwargs)
        res.raise_for_status()
        return res
    except requests.RequestException as exc:
        raise HoursError(f"Couldn't reach {url.split('/')[2]}: {exc}") from exc


# ---------------------------------------------------------------- times

_TIME = r"(\d{1,2})(?::(\d{2}))?\s*([ap])\.?\s*m\.?"
TIME_RE = re.compile(_TIME, re.I)
RANGE_RE = re.compile(_TIME + r"\s*(?:to|-|–|—)\s*" + _TIME, re.I)

#This function was written by us and assisted with Claude
def _minutes(h: str, m: str | None, ampm: str) -> int:
    hour = int(h) % 12 + (12 if ampm.lower() == "p" else 0)
    return hour * 60 + int(m or 0)

# This function was written by us and assisted with Claude
def _range(start: int, end: int) -> list[int]:
    """[start, end] in minutes after midnight; an end at/after midnight rolls past 1440."""
    return [start, end + 1440 if end <= start else end]


def parse_clock(text: str) -> int | None:
    """'9am' / '5:45pm' / '12am' -> minutes after midnight."""
    m = TIME_RE.fullmatch(str(text).strip())
    return _minutes(*m.groups()) if m else None


def fmt_minutes(total: int) -> str:
    total %= 1440
    h, m = divmod(total, 60)
    suffix = "am" if h < 12 else "pm"
    h = h % 12 or 12
    return f"{h}:{m:02d} {suffix}" if m else f"{h} {suffix}"


def fmt_ranges(ranges: list[list[int]]) -> str:
    return ", ".join(f"{fmt_minutes(a)} – {fmt_minutes(b)}" for a, b in ranges)


# ---------------------------------------------------------------- libraries

def _clean(text: object) -> str:
    return re.sub(r"\s+", " ", html.unescape(str(text or ""))).strip()


def _library_day(day: dict) -> dict:
    """One LibCal day -> {date, status, text, ranges, note}."""
    times = day.get("times") or {}
    status = str(times.get("status") or "not-set")
    note = _clean(times.get("note"))
    ranges = []
    for r in times.get("hours") or []:
        start, end = parse_clock(r.get("from", "")), parse_clock(r.get("to", ""))
        if start is not None and end is not None:
            ranges.append(_range(start, end))

    if status == "open" and ranges:
        text = fmt_ranges(ranges)
    elif status == "24hours":
        text, ranges = "Open 24 hours", [[0, 1440]]
    elif status == "closed":
        text = "Closed"
    elif status == "ByApp":
        text = "By appointment"
    elif status == "text":
        text = note or _clean(day.get("rendered")) or "See library website"
        note = ""
    else:
        text = None  # not set
    if note and note.lower() == (text or "").lower():
        note = ""
    return {"date": day.get("date"), "status": status, "text": text, "ranges": ranges, "note": note}


def _days_for(location: dict, start: date, days: int) -> list[dict]:
    by_date = {}
    for week in location.get("weeks") or []:
        for day in (week or {}).values():
            if isinstance(day, dict) and day.get("date"):
                by_date[day["date"]] = _library_day(day)
    out = []
    for i in range(days):
        d = (start + timedelta(days=i)).isoformat()
        out.append(by_date.get(d) or {"date": d, "status": "not-set", "text": None, "ranges": [], "note": ""})
    return out


def _is_placeholder(name: str) -> bool:
    return bool(re.search(r"\b(test|sample)\b", name, re.I)) or name == name.lower()


def parse_libraries(data: dict, start: date, days: int = DAYS) -> list[dict]:
    locations = [l for l in (data or {}).get("locations") or [] if isinstance(l, dict)]
    libraries: dict[str, dict] = {}
    for loc in locations:
        if loc.get("category") != "library":
            continue
        name = _clean(loc.get("name"))
        if not name or _is_placeholder(name):
            continue
        libraries[str(loc.get("lid"))] = {
            "id": str(loc.get("lid")),
            "name": re.sub(r"\s*\|\s*", " | ", name),
            "url": loc.get("url") if str(loc.get("url") or "").startswith("https://") else LIBRARY_HOURS_PAGE,
            "days": _days_for(loc, start, days),
            "departments": [],
        }
    for loc in locations:
        parent = libraries.get(str(loc.get("parent_lid")))
        if loc.get("category") == "department" and parent:
            dept = {"name": _clean(loc.get("name")), "days": _days_for(loc, start, days)}
            if any(d["text"] for d in dept["days"]):
                parent["departments"].append(dept)

    # drop libraries with nothing posted for the whole window (old or unused entries)
    kept = [l for l in libraries.values() if any(d["text"] for d in l["days"]) or l["departments"]]
    order = {n: i for i, n in enumerate(FEATURED_LIBRARIES)}
    for lib in kept:
        lib["featured"] = lib["name"] in order
    kept.sort(key=lambda l: (order.get(l["name"], len(order)), l["name"].lower()))
    return kept


def fetch_libraries(start: date, session=None) -> list[dict]:
    res = _get(LIBCAL_URL, session, params={"iid": LIBCAL_IID, "format": "json", "weeks": 2, "systemTime": 0})
    try:
        data = res.json()
    except ValueError as exc:
        raise HoursError("Harvard Library's hours feed answered in an unexpected format.") from exc
    # LibCal weeks run Sunday-Saturday, so ask from the Sunday on or before `start`.
    return parse_libraries(data, start)


# ---------------------------------------------------------------- gyms

def page_lines(page_html: str) -> list[str]:
    """Visible text of the page's main article, one line per block element."""
    m = re.search(r"<article\b.*?</article>", page_html, re.S | re.I)
    s = m.group(0) if m else page_html
    s = re.sub(r"<(script|style)\b.*?</\1>", " ", s, flags=re.S | re.I)
    s = re.sub(r"<br\s*/?>|</(p|div|li|tr|h\d|td|th)>", "\n", s, flags=re.I)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s).replace("\xa0", " ").replace("�", " ")
    return [re.sub(r"\s+", " ", line).strip() for line in s.split("\n") if line.strip()]


def gym_section(lines: list[str], heading: str) -> list[str]:
    """Lines under a gym's heading in the fitness-center part of the page."""
    starts = [i for i, l in enumerate(lines) if l.startswith(heading) and len(l) < 60]
    if not starts:
        return []
    start = starts[-1]  # the fitness section comes after the pool section's mentions
    out = []
    for line in lines[start + 1:]:
        if any(line.startswith(end) for end in SECTION_ENDS) and not RANGE_RE.search(line):
            break
        out.append(line)
    return out


def _nearest_date(month: int, day: int, today: date) -> date | None:
    options = []
    for year in (today.year - 1, today.year, today.year + 1):
        try:
            options.append(date(year, month, day))
        except ValueError:
            pass
    return min(options, key=lambda d: abs((d - today).days)) if options else None


def _spec(text: str, today: date) -> tuple[list[date], list[int]]:
    """'Thursday, November 26 through Sunday, November 29' -> dates; 'Monday through Thursday' -> weekdays."""
    low = text.lower()
    found = [(m.start(), _nearest_date(MONTHS[m.group(1)], int(m.group(2)), today))
             for m in re.finditer(r"\b(" + "|".join(MONTHS) + r")\s+(\d{1,2})\b", low)]
    found = [(pos, d) for pos, d in found if d]
    if found:
        dates = [d for _, d in found]
        if len(dates) >= 2 and re.search(r"\bthrough\b|\bthru\b|–|—", low[found[0][0]:found[-1][0]]):
            first, last = dates[0], dates[-1]
            dates = [first + timedelta(days=i) for i in range((last - first).days + 1)] if 0 <= (last - first).days <= 31 else dates
        return dates, []

    days = [(m.start(), WEEKDAYS.index(m.group(1))) for m in re.finditer(r"\b(" + "|".join(WEEKDAYS) + r")\b", low)]
    if not days:
        return [], []
    idx = [d for _, d in days]
    if len(idx) == 2 and re.search(r"\bthrough\b|\bthru\b|-|–", low[days[0][0]:days[1][0]]):
        a, b = idx
        idx = [(a + i) % 7 for i in range(((b - a) % 7) + 1)]
    return [], sorted(set(idx))


def parse_gym_hours(lines: list[str], today: date) -> dict:
    """Section lines -> {regular: {weekday: value}, special: {iso date: value}}.
    A value is {"ranges": [[start, end], ...]} or {"closed": True}."""
    regular: dict[int, dict] = {}
    special: dict[str, dict] = {}
    pending = ""
    for line in lines:
        ranges = [_range(_minutes(*m.groups()[:3]), _minutes(*m.groups()[3:])) for m in RANGE_RE.finditer(line)]
        closed = not ranges and re.search(r"\bclosed\b", line, re.I)
        if not ranges and not closed:
            dates, weekdays = _spec(line, today)
            pending = f"{pending} {line}" if (dates or weekdays) else ""
            continue
        cut = RANGE_RE.search(line) if ranges else re.search(r"\bclosed\b", line, re.I)
        dates, weekdays = _spec(f"{pending} {line[:cut.start()]}", today)
        value = {"ranges": ranges} if ranges else {"closed": True}
        for d in dates:
            special[d.isoformat()] = value
        for w in weekdays:
            regular[w] = value
        pending = ""
    return {"regular": regular, "special": special}


def gym_days(parsed: dict, start: date, days: int = DAYS) -> list[dict]:
    out = []
    for i in range(days):
        d = start + timedelta(days=i)
        special = parsed["special"].get(d.isoformat())
        value = special or parsed["regular"].get(d.weekday())
        if not value:
            out.append({"date": d.isoformat(), "text": None, "ranges": [], "special": False})
        elif value.get("closed"):
            out.append({"date": d.isoformat(), "text": "Closed", "ranges": [], "special": bool(special)})
        else:
            out.append({"date": d.isoformat(), "text": fmt_ranges(value["ranges"]),
                        "ranges": value["ranges"], "special": bool(special)})
    return out


def parse_gyms(page_html: str, start: date, days: int = DAYS) -> list[dict]:
    lines = page_lines(page_html)
    gyms = []
    for gym in GYMS:
        section = gym_section(lines, gym["heading"])
        parsed = parse_gym_hours(section, start)
        ok = bool(parsed["regular"] or parsed["special"])
        gyms.append({
            "key": gym["key"],
            "name": gym["name"],
            "url": REC_HOURS_URL,
            "parsed": ok,
            "days": gym_days(parsed, start, days) if ok else [],
            "posted": section[:40],  # shown as-is if parsing failed
        })
    return gyms


def fetch_gyms(start: date, session=None) -> list[dict]:
    return parse_gyms(_get(REC_HOURS_URL, session).text, start)


if __name__ == "__main__":
    today = date.today()
    try:
        for gym in fetch_gyms(today):
            print(gym["name"], "(parsed)" if gym["parsed"] else "(NOT parsed)")
            for d in gym["days"]:
                print(f"  {d['date']}  {d['text'] or '—'}{'  *' if d['special'] else ''}")
        libs = fetch_libraries(today)
        print(f"\n{len(libs)} libraries")
        for lib in libs[:12]:
            print(f"  {lib['name'][:45]:<45} {lib['days'][0]['text'] or '—'}")
    except HoursError as exc:
        sys.exit(str(exc))
