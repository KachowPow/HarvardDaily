from datetime import date

import pytest

import sports_client as sc

TODAY = date(2026, 12, 3)


def vevent(**props):
    return "\r\n".join(["BEGIN:VEVENT", *(f"{k}:{v}" for k, v in props.items()), "END:VEVENT"])


def calendar(*events):
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", *events, "END:VCALENDAR"])


HOME_HOCKEY = vevent(
    UID="vcal_33471-gocrimson.com",
    DTSTART="20261204T230000Z",
    DTEND="20261205T020000Z",
    LOCATION="Cambridge\\, MA, Bright-Landry Hockey Center",
    SUMMARY="Harvard University Women's Ice Hockey vs Princeton - Teddy Bear Toss",
    DESCRIPTION="Harvard University Women's Ice Hockey vs Princeton\\nTV: ESPN+\\nStreaming Video: https://www.espn.com/watch/\\nTickets: https://gocrimson.evenue.net/event/WH26/WH07?a=1&b=2\\n",
    URL="https://gocrimson.com/calendar.aspx?game_id=33471&amp;sport_id=30",
)

AWAY_MEET = vevent(
    UID="vcal_33516-gocrimson.com",
    **{"DTSTART;VALUE=DATE": "20261203", "DTEND;VALUE=DATE": "20261206"},
    LOCATION="Minneapolis\\, MN",
    SUMMARY="Harvard University Men's Swimming and Diving at Minnesota Invitational",
    DESCRIPTION="Harvard University Men's Swimming and Diving at Minnesota Invitational\\n",
    URL="https://gocrimson.com/calendar.aspx?game_id=33516&amp;sport_id=19",
)

PLAYED_TODAY = vevent(
    DTSTART="20261203T170000Z",
    DTEND="20261203T190000Z",
    LOCATION="Lavietes Pavilion",
    SUMMARY="[W] Harvard University Women's Basketball vs Boston College",
    DESCRIPTION="[W] Harvard University Women's Basketball vs Boston College\\nW 81-51\\nStreaming Video: https://example.com/live\\n",
    URL="https://gocrimson.com/calendar.aspx?game_id=1&amp;sport_id=25",
)

LAST_WEEK = vevent(
    DTSTART="20261126T170000Z",
    DTEND="20261126T190000Z",
    LOCATION="Cambridge\\, Mass.",
    SUMMARY="[L] Harvard University Football vs Yale University",
    DESCRIPTION="x\\nL 17-20\\n",
    URL="https://gocrimson.com/calendar.aspx?game_id=2&amp;sport_id=5",
)


def games(*events):
    return sc.build_schedule(calendar(*events), TODAY)["games"]


def test_home_game_fields():
    (g,) = games(HOME_HOCKEY)
    assert g["id"] == "33471"
    assert g["team"] == "Women's Ice Hockey"
    assert g["sport"] == "Ice Hockey"
    assert g["gender"] == "women"
    assert g["at_vs"] == "vs" and g["site"] == "home"
    assert g["opponent"] == "Princeton"
    assert g["note"] == "Teddy Bear Toss"
    assert g["start"] == "2026-12-04T18:00:00"  # 23:00 UTC is 6 pm in Cambridge
    assert g["all_day"] is False
    assert g["location"] == "Bright-Landry Hockey Center, Cambridge, MA"
    assert g["tv"] == "ESPN+"
    assert g["tickets"] == "https://gocrimson.evenue.net/event/WH26/WH07?a=1&b=2"
    assert g["url"] == "https://gocrimson.com/calendar.aspx?game_id=33471&sport_id=30"
    assert g["result"] == ""


def test_multi_day_away_meet():
    (g,) = games(AWAY_MEET)
    assert g["site"] == "away"
    assert g["all_day"] is True
    assert g["start"] == "2026-12-03"
    assert g["end"] == "2026-12-05"  # DTEND is exclusive
    assert g["location"] == "Minneapolis, MN"


def test_past_games_dropped_but_today_kept_with_result():
    out = games(LAST_WEEK, PLAYED_TODAY)
    assert [g["team"] for g in out] == ["Women's Basketball"]
    assert out[0]["result"] == "W 81-51"
    assert out[0]["site"] == "home"


def test_multi_day_event_still_running_is_kept():
    started = AWAY_MEET.replace("20261203", "20261201")
    assert len(games(started)) == 1


def test_games_sorted_all_day_first_then_by_time():
    out = games(HOME_HOCKEY, AWAY_MEET, PLAYED_TODAY)
    assert [g["id"] for g in out] == ["33516", "1", "33471"]


def test_every_team_listed_even_out_of_season():
    teams = sc.build_schedule(calendar(HOME_HOCKEY), TODAY)["teams"]
    names = {t["name"] for t in teams}
    assert {"Baseball", "Men's Lacrosse", "Women's Golf", "Wrestling"} <= names
    rowing = [t for t in teams if t["sport"] == "Rowing"]
    assert len(rowing) == 4
    assert next(t for t in teams if t["name"] == "Baseball")["url"].endswith("/sports/baseball/schedule")


def test_unknown_team_still_parsed_and_listed():
    ev = HOME_HOCKEY.replace("Women's Ice Hockey", "Women's Nordic Skiing")
    sched = sc.build_schedule(calendar(ev), TODAY)
    assert sched["games"][0]["team"] == "Women's Nordic Skiing"
    assert sched["games"][0]["sport"] == "Nordic Skiing"
    assert any(t["name"] == "Women's Nordic Skiing" for t in sched["teams"])


@pytest.mark.parametrize("raw, expected", [
    ("Cambridge\\, MA, Blodgett Pool", "Blodgett Pool, Cambridge, MA"),
    ("The Ott Center | Philadelphia\\, Pa. ", "The Ott Center, Philadelphia, Pa."),
    ("TBA", ""),
    ("Campus Sites", ""),
    ("Boston\\, MA, T.D. Garden", "T.D. Garden, Boston, MA"),
])
def test_location_cleanup(raw, expected):
    assert sc._location(raw) == expected


def test_neutral_and_unknown_sites():
    neutral = HOME_HOCKEY.replace("Cambridge\\, MA, Bright-Landry Hockey Center", "Boston\\, MA, T.D. Garden")
    unknown = HOME_HOCKEY.replace("Cambridge\\, MA, Bright-Landry Hockey Center", "TBA")
    assert games(neutral)[0]["site"] == "neutral"
    assert games(unknown)[0]["site"] is None


def test_unsafe_links_dropped():
    ev = HOME_HOCKEY.replace("https://gocrimson.evenue.net", "javascript:alert(1)//").replace(
        "URL:https://gocrimson.com", "URL:javascript:x//")
    (g,) = games(ev)
    assert g["tickets"] is None
    assert g["url"] == sc.CALENDAR_URL


def test_folded_lines_and_bad_rows():
    folded = HOME_HOCKEY.replace("vs Princeton - Teddy", "vs Prince\r\n ton - Teddy")
    broken = vevent(SUMMARY="Something else entirely", DTSTART="20261210T170000Z")
    out = games(folded, broken)
    assert [g["opponent"] for g in out] == ["Princeton"]


def test_bot_filter_page_raises():
    class Res:
        text = "<html><script src='/_Incapsula_Resource'></script></html>"
        def raise_for_status(self): pass

    class Session:
        def get(self, *a, **k): return Res()

    with pytest.raises(sc.SportsError):
        sc.fetch_calendar(Session())
