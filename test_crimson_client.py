import pytest

import crimson_client as cc


def test_parses_titles_and_makes_urls_absolute():
    payload = {"data": {"mostRead": [
        {"title": " Big Story ", "url": "/article/2026/11/25/big-story/",
         "imgUrl": "https://thumbnails.thecrimson.com/a.jpg"},
    ]}}
    assert cc.parse_most_read(payload) == [{
        "title": "Big Story",
        "url": "https://www.thecrimson.com/article/2026/11/25/big-story/",
        "image": "https://thumbnails.thecrimson.com/a.jpg",
    }]


def test_drops_bad_rows_and_unsafe_links():
    payload = {"data": {"mostRead": [
        {"title": "No link"},
        {"title": "", "url": "/article/x/"},
        {"title": "Script", "url": "javascript:alert(1)"},
        "not a dict",
        {"title": "Fine", "url": "/article/ok/", "imgUrl": "javascript:alert(1)"},
    ]}}
    assert cc.parse_most_read(payload) == [
        {"title": "Fine", "url": "https://www.thecrimson.com/article/ok/", "image": None},
    ]


def test_respects_limit():
    rows = [{"title": f"T{i}", "url": f"/article/{i}/"} for i in range(10)]
    assert len(cc.parse_most_read({"data": {"mostRead": rows}}, limit=5)) == 5


def test_empty_answer_is_empty_list():
    assert cc.parse_most_read({"data": {"mostRead": None}}) == []


def test_graphql_error_raises():
    with pytest.raises(cc.CrimsonError):
        cc.parse_most_read({"errors": [{"message": "boom"}], "data": None})
