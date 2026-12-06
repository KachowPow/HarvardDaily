"""
The Harvard Crimson's "Most Read" articles.

thecrimson.com fills its "Most Read Articles" box from a public GraphQL endpoint
after the page loads, so the list isn't in the homepage HTML. We ask that same
endpoint for the same list. robots.txt on thecrimson.com allows all crawling.

CLI:   python crimson_client.py
"""

#The code below is AI generated

from __future__ import annotations

import json
import sys
from urllib.parse import urljoin, urlparse

import requests

SITE = "https://www.thecrimson.com"
GRAPHQL_URL = "https://api.thecrimson.com/graphql"
USER_AGENT = "TheHarvardDaily/1.0 (student dashboard)"
TIMEOUT = 10

MOST_READ_QUERY = """
query MostReadQuery {
  mostRead(context: "content") {
    title
    url
    imgUrl(width: 400, height: 300)
  }
}
"""


class CrimsonError(RuntimeError):
    """The Crimson couldn't be reached or answered with something unexpected."""


def _safe_url(raw: object, base: str | None = None) -> str | None:
    """Absolute http(s) URL, or None. Keeps javascript: and other schemes off the page."""
    if not isinstance(raw, str) or not raw.strip():
        return None
    url = urljoin(base, raw.strip()) if base else raw.strip()
    return url if urlparse(url).scheme in ("http", "https") else None


def parse_most_read(payload: dict, limit: int = 5) -> list[dict]:
    """Turn the GraphQL answer into [{title, url, image}], dropping malformed rows."""
    if payload.get("errors") and not payload.get("data"):
        raise CrimsonError(f"The Crimson's API returned an error: {payload['errors']}")
    rows = (payload.get("data") or {}).get("mostRead") or []
    articles = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        title = (row.get("title") or "").strip()
        url = _safe_url(row.get("url"), SITE)
        if not title or not url:
            continue
        #Keep first 5 articles
        articles.append({"title": title, "url": url, "image": _safe_url(row.get("imgUrl"))})
        if len(articles) == limit:
            break
    return articles


def fetch_most_read(limit: int = 5, session: requests.Session | None = None) -> list[dict]:
    http = session or requests
    try:
        res = http.post(
            GRAPHQL_URL,
            json={"query": MOST_READ_QUERY},
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT,
        )
        res.raise_for_status()
        payload = res.json()
    except (requests.RequestException, ValueError) as exc:
        raise CrimsonError(f"Couldn't reach The Crimson: {exc}") from exc
    return parse_most_read(payload, limit)


if __name__ == "__main__":
    try:
        print(json.dumps(fetch_most_read(), indent=2, ensure_ascii=False))
    except CrimsonError as exc:
        sys.exit(str(exc))
