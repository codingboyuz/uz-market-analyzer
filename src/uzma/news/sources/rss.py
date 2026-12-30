"""RSS manbalari: httpx (ETag / If-Modified-Since) + feedparser. Faqat sarlavha, ≤500 belgi parcha, havola."""

from __future__ import annotations

import calendar
import hashlib
import time
import urllib.robotparser
from dataclasses import dataclass
from datetime import UTC, datetime
from urllib.parse import urlsplit

import feedparser
import httpx

from uzma.news.sources import RawItem
from uzma.news.text import detect_lang, snippet, strip_html

ROBOTS_TTL = 24 * 3600
_robots: dict[str, tuple[float, urllib.robotparser.RobotFileParser]] = {}


@dataclass
class FeedResult:
    items: list[RawItem]
    not_modified: bool
    etag: str | None
    last_modified: str | None


def host_of(url: str) -> str:
    return urlsplit(url).netloc.lower().removeprefix("www.")


def robots_allowed(client: httpx.Client, url: str, user_agent: str) -> bool:
    """robots.txt (24 soat keshlanadi). Fayl yo'q (4xx) — ruxsat; tarmoq xatosi — ehtiyotkorlik bilan rad."""
    parts = urlsplit(url)
    base = f"{parts.scheme}://{parts.netloc}"
    cached = _robots.get(base)
    if cached is None or time.monotonic() - cached[0] > ROBOTS_TTL:
        rp = urllib.robotparser.RobotFileParser()
        r = client.get(f"{base}/robots.txt")
        if r.status_code >= 500:
            raise httpx.HTTPStatusError("robots.txt 5xx", request=r.request, response=r)
        rp.parse(r.text.splitlines() if r.status_code < 400 else [])
        _robots[base] = (time.monotonic(), rp)
        cached = _robots[base]
    return cached[1].can_fetch(user_agent, url)


def _published(e) -> datetime | None:
    for k in ("published_parsed", "updated_parsed"):
        st = e.get(k)
        if st:
            return datetime.fromtimestamp(calendar.timegm(st), UTC).replace(tzinfo=None)
    return None


def fetch_feed(client: httpx.Client, url: str, etag: str | None, last_modified: str | None,
               default_lang: str | None) -> FeedResult:
    headers = {}
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified
    r = client.get(url, headers=headers)
    if r.status_code == 304:
        return FeedResult([], True, etag, last_modified)
    r.raise_for_status()
    feed = feedparser.parse(r.content)
    if feed.bozo and not feed.entries:
        raise ValueError(f"RSS o'qilmadi: {feed.get('bozo_exception')!r}"[:200])
    items = []
    for e in feed.entries:
        title = strip_html(e.get("title", "")).strip()
        link = e.get("link")
        if not title:
            continue
        ext = e.get("id") or link or hashlib.sha1(title.encode()).hexdigest()
        summ = strip_html(e.get("summary", "") or e.get("description", ""))
        lang = detect_lang(f"{title} {summ[:200]}") or default_lang
        items.append(RawItem(str(ext)[:255], title[:500], snippet(summ), link, _published(e), lang))
    return FeedResult(items, False, r.headers.get("ETag"), r.headers.get("Last-Modified"))
