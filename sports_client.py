"""
Upcoming Harvard varsity games from Harvard Athletics (gocrimson.com).

gocrimson.com runs on SIDEARM Sports, which publishes the whole season for every team
as one iCalendar feed:

    https://gocrimson.com/calendar.ashx/calendar.ics?sport_id=0

Each VEVENT looks like:

    DTSTART:20261204T230000Z                      (UTC; all-day events use VALUE=DATE)
    LOCATION:Cambridge\\, MA, Bright-Landry Hockey Center
    SUMMARY:Harvard University Women's Ice Hockey vs Princeton - Teddy Bear Toss
    DESCRIPTION:...\\nTV: ESPN+\\nStreaming Video: https://...\\nTickets: https://...\\n
    URL:https://gocrimson.com/calendar.aspx?game_id=33471&amp;sport_id=30

Games already played carry a result tag ("[W] Harvard University ...") and the score on
the description's second line.

The site sits behind a bot filter that starts refusing an address after a burst of
requests, so fetch this at most about once an hour (app.py caches it) and nothing else.

CLI:   python sports_client.py
"""
from __future__ import annotations

import html
import re
import sys
from datetime import date, datetime, timedelta, timezone
from urllib.parse import urlparse
from zoneinfo import ZoneInfo

import requests

FEED_URL = "https://gocrimson.com/calendar.ashx/calendar.ics?sport_id=0"
CALENDAR_URL = "https://gocrimson.com/calendar"
TEAM_URL = "https://gocrimson.com/sports/{slug}/schedule"
USER_AGENT = "TheHarvardDaily/1.0 (student dashboard)"
TIMEOUT = 20
EASTERN = ZoneInfo("America/New_York")

# Every Harvard varsity team: (name as the feed writes it, gocrimson.com slug, gender).
# Teams out of season have no games in the feed, so this list is what lets the page
# offer a filter for every sport all year. gender None = one combined men's/women's team.
TEAMS = [
    ("Baseball", "baseball", "men"),
    ("Men's Basketball", "mens-basketball", "men"),
    ("Women's Basketball", "womens-basketball", "women"),
    ("Cross Country", "cross-country", None),
    ("Men's Fencing", "mens-fencing", "men"),
    ("Women's Fencing", "womens-fencing", "women"),
    ("Field Hockey", "field-hockey", "women"),
    ("Football", "football", "men"),
    ("Men's Golf", "mens-golf", "men"),
    ("Women's Golf", "womens-golf", "women"),
    ("Men's Heavyweight Rowing", "mens-heavyweight-rowing", "men"),
    ("Women's Heavyweight Rowing", "womens-heavyweight-rowing", "women"),
    ("Men's Lightweight Rowing", "mens-lightweight-rowing", "men"),
    ("Women's Lightweight Rowing", "womens-lightweight-rowing", "women"),
    ("Men's Ice Hockey", "mens-ice-hockey", "men"),
    ("Women's Ice Hockey", "womens-ice-hockey", "women"),
    ("Men's Lacrosse", "mens-lacrosse", "men"),
    ("Women's Lacrosse", "womens-lacrosse", "women"),
    ("Women's Rugby", "womens-rugby", "women"),
    ("Sailing", "mens-sailing", None),
    ("Skiing", "skiing", None),
    ("Men's Soccer", "mens-soccer", "men"),
    ("Women's Soccer", "womens-soccer", "women"),
    ("Softball", "softball", "women"),
    ("Men's Squash", "mens-squash", "men"),
    ("Women's Squash", "womens-squash", "women"),
    ("Men's Swimming and Diving", "mens-swimming-and-diving", "men"),
    ("Women's Swimming and Diving", "womens-swimming-and-diving", "women"),
    ("Men's Tennis", "mens-tennis", "men"),
    ("Women's Tennis", "womens-tennis", "women"),
    ("Track & Field", "mens-track-and-field", None),
    ("Men's Volleyball", "mens-volleyball", "men"),
    ("Women's Volleyball", "womens-volleyball", "women"),
    ("Men's Water Polo", "mens-water-polo", "men"),
    ("Women's Water Polo", "womens-water-polo", "women"),
    ("Wrestling", "wrestling", "men"),
]

#Code below is AI generated
_TEAM_INFO = {name: (slug, gender) for name, slug, gender in TEAMS}
# Longest first, so "Men's Swimming and Diving" wins over anything shorter it starts with.
_TEAM_NAMES = sorted(_TEAM_INFO, key=len, reverse=True)

# A "vs" game here is a home game; "vs" anywhere else is a neutral site.
HOME_PLACES = re.compile(
    r"cambridge|allston|lavietes|bright[- ]landry|blodgett|malkin|harvard stadium|"
    r"gordon (indoor )?track|jordan field|o'?donnell field|soldiers field|murr center|"
    r"palmer dixon|barnes field|beren tennis|newell boathouse|weld boathouse|"
    r"harvard university|mclevy|lee family",
    re.I,
)
UNKNOWN_PLACES = re.compile(r"^(tba|tbd|campus sites?)?$", re.I)


class SportsError(RuntimeError):
    """The athletics calendar couldn't be reached or answered with something unexpected."""


# ---------------------------------------------------------------- small helpers

def sport_of(team: str) -> str:
    """Men's/Women's teams of one sport share a filter: "Women's Ice Hockey" -> "Ice Hockey".
    Heavyweight and lightweight crews all count as "Rowing"."""
    s = re.sub(r"^(Men's|Women's)\s+", "", team)
    return "Rowing" if s.endswith("Rowing") else s


def gender_of(team: str) -> str | None:
    if team in _TEAM_INFO:
        return _TEAM_INFO[team][1]
    if team.startswith("Men's"):
        return "men"
    if team.startswith("Women's"):
        return "women"
    return None


def _safe_url(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    url = html.unescape(raw.strip())
    return url if urlparse(url).scheme in ("http", "https") else None


def _unescape(value: str) -> str:
    """iCalendar text escapes: \\n, \\, \\; and \\\\."""
    return re.sub(r"\\([nN,;\\])", lambda m: "\n" if m.group(1) in "nN" else m.group(1), value)


# ---------------------------------------------------------------- iCalendar


# This function was written by us and assisted with Claude


def parse_ics_events(text: str) -> list[dict[str, tuple[str, str]]]:
    """Split a calendar into VEVENTs: {PROPERTY: (params, raw value)}."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"\n[ \t]", "", text)  # unfold continuation lines
    events, current = [], None
    for line in text.split("\n"):
        if line == "BEGIN:VEVENT":
            current = {}
        elif line == "END:VEVENT":
            if current is not None:
                events.append(current)
            current = None
        elif current is not None and ":" in line:
            head, value = line.split(":", 1)
            name, _, params = head.partition(";")
            current.setdefault(name.upper(), (params, value))
    return events


def _parse_when(params: str, value: str) -> tuple[datetime | date | None, bool]:
    """-> (local datetime or date, all_day)."""
    value = value.strip()
    try:
        if "VALUE=DATE" in params.upper() or re.fullmatch(r"\d{8}", value):
            return datetime.strptime(value, "%Y%m%d").date(), True
        if value.endswith("Z"):
            utc = datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=timezone.utc)
            return utc.astimezone(EASTERN).replace(tzinfo=None), False
        return datetime.strptime(value, "%Y%m%dT%H%M%S"), False  # floating: treat as local
    except ValueError:
        return None, False


def _location(raw: str) -> str:
    """'Cambridge, MA, Bright-Landry Hockey Center' -> 'Bright-Landry Hockey Center, Cambridge, MA'
    'The Ott Center | Philadelphia, Pa.' -> 'The Ott Center, Philadelphia, Pa.'"""
    s = " ".join(_unescape(raw).split())
    if UNKNOWN_PLACES.match(s):
        return ""
    s = re.sub(r"\s*\|\s*", ", ", s)
    parts = [p.strip() for p in s.split(",") if p.strip()]
    # City, ST, Venue  ->  Venue, City, ST
    if len(parts) >= 3 and len(parts[1].rstrip(".")) <= 5:
        parts = [", ".join(parts[2:]), parts[0], parts[1]]
    return ", ".join(parts)


def _split_summary(summary: str) -> tuple[str, str, str, str] | None:
    """'[W] Harvard University Men's Ice Hockey vs Yale - Teddy Bear Toss'
    -> ("Men's Ice Hockey", 'vs', 'Yale', 'Teddy Bear Toss')."""
    s = " ".join(summary.split())
    s = re.sub(r"^\[[A-Z]\]\s*", "", s)
    s = re.sub(r"^Harvard University\s+", "", s)
    # Known team names first; otherwise the first " vs "/" at " ends the team name.
    team = next((t for t in _TEAM_NAMES if s.startswith(t + " ")), None)
    m = re.match(r"(vs\.?|at)\s+(.+)$", s[len(team):].strip()) if team else None
    if not m:
        m = re.match(r"(.+?)\s+(vs\.?|at)\s+(.+)$", s)
        if not m:
            return None
        team, m = m.group(1), re.match(r"(vs\.?|at)\s+(.+)$", s[len(m.group(1)):].strip())
    at_vs = "at" if m.group(1) == "at" else "vs"
    opponent, _, note = m.group(2).partition(" - ")
    return team, at_vs, opponent.strip(), note.strip()


def _description(raw: str) -> dict[str, str]:
    """Pull the labelled lines (TV, Streaming Video, Tickets, Radio) and a result line."""
    out: dict[str, str] = {}
    lines = [line.strip() for line in _unescape(raw).split("\n")]
    for line in lines[1:]:  # line 0 repeats the summary
        if not line:
            continue
        label, sep, value = line.partition(": ")
        if sep and label in ("TV", "Streaming Video", "Tickets", "Radio", "Live Stats", "Streaming Audio"):
            out.setdefault(label, value.strip())
        elif "result" not in out:
            out["result"] = line
    return out

# This function was written by us and assisted with Claude
def _site(at_vs: str, location: str) -> str | None:
    if at_vs == "at":
        return "away"
    if not location:
        return None
    return "home" if HOME_PLACES.search(location) else "neutral"


def parse_game(event: dict[str, tuple[str, str]]) -> dict | None:
    """One VEVENT -> a flat dict for the frontend, or None if it isn't a usable game."""
    summary = _unescape(event.get("SUMMARY", ("", ""))[1])
    parts = _split_summary(summary)
    start, all_day = _parse_when(*event.get("DTSTART", ("", "")))
    if not parts or not start:
        return None
    team, at_vs, opponent, note = parts
    end, _ = _parse_when(*event.get("DTEND", ("", "")))
    if all_day and isinstance(end, date) and not isinstance(end, datetime):
        end = end - timedelta(days=1)  # DTEND is exclusive for all-day events
        if end <= start:
            end = None
    elif all_day:
        end = None

    location = _location(event.get("LOCATION", ("", ""))[1])
    info = _description(event.get("DESCRIPTION", ("", ""))[1])
    played = re.match(r"^\[([A-Z])\]", summary.strip())
    url = _safe_url(event.get("URL", ("", ""))[1]) or CALENDAR_URL
    game_id = re.search(r"game_id=(\d+)", url)

    return {
        "id": game_id.group(1) if game_id else (event.get("UID", ("", ""))[1] or url),
        "team": team,
        "sport": sport_of(team),
        "gender": gender_of(team),
        "opponent": opponent,
        "note": note,
        "at_vs": at_vs,
        "site": _site(at_vs, location),
        "start": start.isoformat(),
        "end": end.isoformat() if end else None,
        "all_day": all_day,
        "location": location,
        "tv": info.get("TV", ""),
        "watch": _safe_url(info.get("Streaming Video")),
        "tickets": _safe_url(info.get("Tickets")),
        "result": info.get("result", "") if played else "",
        "url": url,
    }


def _game_date(game: dict) -> str:
    return (game["end"] or game["start"])[:10]


def build_schedule(text: str, today: date) -> dict:
    """Whole calendar -> today's and future games, oldest first, plus every team."""
    games = [g for g in (parse_game(e) for e in parse_ics_events(text)) if g]
    upcoming = [g for g in games if _game_date(g) >= today.isoformat()]
    upcoming.sort(key=lambda g: (g["start"][:10], g["all_day"] is False, g["start"], g["team"]))

    teams = {name: {"name": name, "sport": sport_of(name), "gender": gender,
                    "url": TEAM_URL.format(slug=slug)}
             for name, slug, gender in TEAMS}
    for g in games:  # a team the list above doesn't know yet still gets a filter
        teams.setdefault(g["team"], {"name": g["team"], "sport": g["sport"], "gender": g["gender"],
                                     "url": CALENDAR_URL})
    return {
        "today": today.isoformat(),
        "calendar_url": CALENDAR_URL,
        "teams": sorted(teams.values(), key=lambda t: (t["sport"], t["name"])),
        "games": upcoming,
    }


def fetch_calendar(session: requests.Session | None = None) -> str:
    try:
        res = (session or requests).get(FEED_URL, headers={"User-Agent": USER_AGENT}, timeout=TIMEOUT)
        res.raise_for_status()
    except requests.RequestException as exc:
        raise SportsError(f"Couldn't reach Harvard Athletics: {exc}") from exc
    text = res.text
    if "BEGIN:VCALENDAR" not in text[:200]:
        # Their bot filter answers with a small HTML page instead of the calendar.
        raise SportsError("Harvard Athletics isn't serving its calendar right now. Try again in a little while.")
    return text


def fetch_schedule(today: date | None = None, session: requests.Session | None = None) -> dict:
    return build_schedule(fetch_calendar(session), today or datetime.now(EASTERN).date())


if __name__ == "__main__":
    try:
        schedule = fetch_schedule()
    except SportsError as exc:
        sys.exit(str(exc))
    games = schedule["games"]
    print(f"{len(games)} upcoming games across {len({g['team'] for g in games})} teams")
    for g in games[:15]:
        when = "all day" if g["all_day"] else g["start"][11:16]
        print(f"  {g['start'][:10]} {when:>7}  {g['team']} {g['at_vs']} {g['opponent']}"
              f"  [{g['site'] or '?'}]  {g['location']}")
