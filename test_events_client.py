from datetime import date

import events_client as ec

WEEK = date(2026, 11, 26)


def row(**overrides):
    base = {
        "eventID": 1,
        "title": "Talk &amp; Q&#8217;s",
        "description": "First line.<br /><br />Second <b>line</b>.",
        "location": '<a href="http://maps.google.com/">Science Center<br />1 Oxford St.<br />Cambridge</a>',
        "locationType": "In-Person",
        "webLink": '<a href="https://example.harvard.edu/talk" target="_blank">example…</a>',
        "startDateTime": "2026-11-27T16:00:00",
        "endDateTime": "2026-11-27T17:30:00",
        "allDay": False,
        "canceled": False,
        "eventImage": {"url": "https://www.trumba.com/i/abc.jpg"},
        "permaLinkUrl": "https://news.harvard.edu/gazette/harvard-events/events-calendar/?x=1",
        "customFields": [
            {"label": "Gazette Classification", "value": "Lecture, Science"},
            {"label": "Organization/Sponsor", "value": "Physics &amp; Co"},
            {"label": "Cost", "value": "Free"},
            {"label": "Harvard Key Required", "value": "No"},
        ],
    }
    base.update(overrides)
    return base


def test_parse_event_cleans_html_and_fields():
    e = ec.parse_event(row())
    assert e["title"] == "Talk & Q’s"
    assert e["location"] == "Science Center\n1 Oxford St.\nCambridge"
    assert e["summary"] == "First line. Second line."
    assert e["categories"] == ["Lecture", "Science"]
    assert e["sponsor"] == "Physics & Co"
    assert e["cost"] == "Free"
    assert e["harvard_key"] is False
    assert e["more_info"] == "https://example.harvard.edu/talk"
    assert e["image"] == "https://www.trumba.com/i/abc.jpg"


def test_unsafe_links_are_dropped():
    e = ec.parse_event(row(webLink='<a href="javascript:alert(1)">x</a>', permaLinkUrl="javascript:x",
                           eventImage={"url": "data:image/png;base64,AAAA"}))
    assert e["more_info"] is None
    assert e["image"] is None
    assert e["url"] == ec.CALENDAR_URL


def test_rows_without_title_or_date_are_skipped():
    assert ec.parse_event(row(title="")) is None
    assert ec.parse_event(row(startDateTime="not a date")) is None
    assert ec.parse_event("nope") is None


def test_long_description_is_trimmed_on_a_word():
    e = ec.parse_event(row(description="word " * 200))
    assert len(e["summary"]) <= ec.SUMMARY_CHARS + 1
    assert e["summary"].endswith("…")


def test_build_week_groups_by_day_and_dedupes_exhibitions():
    exhibit = lambda day, eid: row(
        eventID=eid, title="Rubies", startDateTime=f"2026-11-{day}T10:00:00",
        customFields=[{"label": "Gazette Classification", "value": "Exhibitions, Art/Design"}],
    )
    rows = [
        row(eventID=1, startDateTime="2026-11-27T16:00:00"),
        row(eventID=2, title="Morning", startDateTime="2026-11-27T09:00:00"),
        row(eventID=3, title="Cancelled", canceled=True),
        row(eventID=4, title="Long show", startDateTime="2026-05-15T09:00:00",
            customFields=[{"label": "Gazette Classification", "value": "Special Events"}]),
        exhibit(27, 10), exhibit(28, 11), exhibit(29, 12),
    ]
    week = ec.build_week(rows, WEEK)

    assert [d["date"] for d in week["days"]] == [f"2026-11-{d}" for d in range(26, 31)] + ["2026-12-01", "2026-12-02"]
    nov27 = week["days"][1]["events"]
    assert [e["title"] for e in nov27] == ["Morning", "Talk & Q’s"]  # sorted by time, canceled dropped
    assert [e["title"] for e in week["ongoing"]] == ["Long show", "Rubies"]  # one Rubies, not three
    assert sum(len(d["events"]) for d in week["days"]) == 2


def test_build_week_tolerates_garbage():
    week = ec.build_week(None, WEEK)
    assert all(d["events"] == [] for d in week["days"])
    assert week["ongoing"] == []


def test_something_repeating_daily_counts_as_ongoing():
    daily = [row(eventID=20 + d, title="Pop Quiz", startDateTime=f"2026-11-{d}T09:00:00",
                 customFields=[{"label": "Gazette Classification", "value": "Special Events"}])
             for d in (26, 27, 28)]
    twice = [row(eventID=30 + d, title="Film", startDateTime=f"2026-11-{d}T19:00:00") for d in (27, 28)]
    week = ec.build_week(daily + twice, WEEK)
    assert [e["title"] for e in week["ongoing"]] == ["Pop Quiz"]
    assert sum(len(d["events"]) for d in week["days"]) == 2  # a film showing twice stays in the days
