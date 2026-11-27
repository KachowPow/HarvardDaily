from datetime import date

import hours_client as hc

TODAY = date(2026, 11, 26)  # a Thursday

REC_PAGE = """
<html><body><nav>Malkin Athletic Center Hemenway Gymnasium (menu)</nav>
<article>
<h2>Pool hours</h2><p>MAC Pool 7 AM - 7 PM</p>
<h3>Fitness center hours</h3>
<h4>Malkin Athletic Center (MAC)</h4>
<p>Academic Year Hours</p>
<p>Monday through Thursday</p><p>6:00AM to 10:00PM</p>
<p>Friday</p><p>6:00AM to 7:00PM</p>
<p>Saturday</p><p>9:00AM to 5:00PM</p>
<p>Sunday</p><p>9:00AM to 9:00PM</p>
<p>Thanksgiving Recess Hours</p>
<p>Wednesday, November 25</p><p>CLOSED</p>
<p>Thursday, November 26 and</p><p>Friday, November 27 - CLOSED</p>
<p>Saturday, November 28</p><p>9:00AM&nbsp;to 4:00PM</p>
<h4>Hemenway Gymnasium</h4>
<p>Monday through Thursday</p><p>6:00AM to 11:00PM</p>
<p>Thursday, November 26 through</p><p>Sunday, November 29</p><p>- CLOSED</p>
<h4>Quadrangle Recreational Athletic Center (QRAC)</h4>
<p>Monday through Friday</p><p>1:00AM to 2:00AM</p>
</article></body></html>
"""


def test_gym_hours_use_holiday_exceptions_then_regular_weekdays():
    mac, hem = hc.parse_gyms(REC_PAGE, TODAY)
    assert mac["parsed"] and hem["parsed"]
    assert [(d["date"][-2:], d["text"], d["special"]) for d in mac["days"]] == [
        ("26", "Closed", True),          # "Thursday, November 26 and / Friday, November 27 - CLOSED"
        ("27", "Closed", True),
        ("28", "9 am – 4 pm", True),     # holiday Saturday overrides the regular 9-5
        ("29", "9 am – 9 pm", False),    # regular Sunday
        ("30", "6 am – 10 pm", False),   # regular Monday
        ("01", "6 am – 10 pm", False),
        ("02", "6 am – 10 pm", False),
    ]


def test_gym_date_range_with_through_and_section_boundaries():
    _, hem = hc.parse_gyms(REC_PAGE, TODAY)
    texts = [d["text"] for d in hem["days"]]
    assert texts[:4] == ["Closed"] * 4                 # Nov 26 through Nov 29
    assert texts[4] == "6 am – 11 pm"                  # Monday, regular
    assert all(t != "1 am – 2 am" for t in texts)      # QRAC's hours didn't leak in


def test_unparseable_gym_page_falls_back_to_posted_text():
    page = "<article><h4>Malkin Athletic Center (MAC)</h4><p>Hours vary, call us.</p></article>"
    mac = hc.parse_gyms(page, TODAY)[0]
    assert not mac["parsed"] and mac["days"] == []
    assert mac["posted"] == ["Hours vary, call us."]


def test_year_is_inferred_across_new_year():
    dates, _ = hc._spec("Saturday, January 2", date(2026, 12, 28))
    assert dates == [date(2027, 1, 2)]


def libcal_day(d, status, hours=None, note=None, rendered=""):
    times = {"status": status}
    if hours:
        times["hours"] = [{"from": a, "to": b} for a, b in hours]
    if note:
        times["note"] = note
    return {"date": d, "times": times, "rendered": rendered}


def test_libraries_parse_statuses_and_filter_placeholders():
    week = {
        "Thursday": libcal_day("2026-11-26", "closed", note="Thanksgiving"),
        "Friday": libcal_day("2026-11-27", "open", [("8am", "12am")]),
        "Saturday": libcal_day("2026-11-28", "24hours"),
        "Sunday": libcal_day("2026-11-29", "ByApp"),
        "Monday": libcal_day("2026-11-30", "text", note="Call ahead"),
        "Tuesday": libcal_day("2026-12-01", "open", [("10am", "1pm"), ("2pm", "5:45pm")]),
    }
    data = {"locations": [
        {"lid": 1, "category": "library", "name": "Zeta Library", "url": "", "weeks": [week]},
        {"lid": 2, "category": "library", "name": "Lamont Library", "url": "https://x.harvard.edu", "weeks": [week]},
        {"lid": 3, "category": "department", "parent_lid": 2, "name": "Main Desk", "weeks": [week]},
        {"lid": 4, "category": "library", "name": "TEST Cabot Seats", "weeks": [week]},
        {"lid": 5, "category": "library", "name": "widener", "weeks": [week]},
        {"lid": 6, "category": "library", "name": "Nothing Posted", "weeks": [{}]},
    ]}
    libs = hc.parse_libraries(data, TODAY)
    assert [l["name"] for l in libs] == ["Lamont Library", "Zeta Library"]  # featured first; junk dropped
    lamont = libs[0]
    assert lamont["featured"] and lamont["url"] == "https://x.harvard.edu"
    assert libs[1]["url"] == hc.LIBRARY_HOURS_PAGE
    assert [d["text"] for d in lamont["days"]] == [
        "Closed", "8 am – 12 am", "Open 24 hours", "By appointment", "Call ahead",
        "10 am – 1 pm, 2 pm – 5:45 pm", None]
    assert lamont["days"][0]["note"] == "Thanksgiving"
    assert lamont["days"][1]["ranges"] == [[480, 1440]]   # midnight close rolls past 1440
    assert lamont["departments"][0]["name"] == "Main Desk"


def test_clock_helpers():
    assert hc.parse_clock("12am") == 0 and hc.parse_clock("12pm") == 720 and hc.parse_clock("5:45pm") == 1065
    assert hc.fmt_minutes(1440) == "12 am" and hc.fmt_minutes(570) == "9:30 am"
