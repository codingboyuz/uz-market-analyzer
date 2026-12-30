"""Manbalardan yangiliklarni yig'ish: jadval, robots.txt, sayt bo'yicha limit, xatolar hisobi.

* Har manba o'z intervalida (faktlar: savdo kunlari 09–18 da 1 daq, boshqa vaqtda 10 daq).
* Bitta saytga ≤ 1 so'rov / `news_min_host_interval_seconds` (openinfo API bundan mustasno —
  uning o'z limiti bor: ≤ 60 so'rov/daq, ketma-ket).
* 3 ta ketma-ket xatodan keyin manba o'chiriladi; admin `check_health` orqali xabar oladi.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

import httpx
from sqlalchemy import select

from uzma.config import TASHKENT, Settings
from uzma.database import utcnow
from uzma.models.db import NewsItem, NewsSource
from uzma.news.sources import SEED_SOURCES, RawItem, rss
from uzma.news.sources import openinfo as oi
from uzma.news.text import content_hash, detect_lang

log = logging.getLogger(__name__)
MAX_ERRORS = 3


def seed_sources(sf) -> int:
    n = 0
    with sf.begin() as s:
        have = {x.key for x in s.execute(select(NewsSource)).scalars()}
        for key, name, kind, url, lang, interval, allow_llm in SEED_SOURCES:
            if key not in have:
                s.add(NewsSource(key=key, name=name, kind=kind, url=url, lang=lang,
                                 interval_seconds=interval, allow_llm=allow_llm, active=True))
                n += 1
    return n


def trading_hours(now_local: datetime) -> bool:
    return now_local.weekday() < 5 and 9 <= now_local.hour < 18


def effective_interval(src: NewsSource, now_local: datetime) -> int:
    if src.kind == "openinfo_facts":
        return 60 if trading_hours(now_local) else 600
    return src.interval_seconds


def due_sources(sources: list[NewsSource], now_utc: datetime, now_local: datetime,
                host_gap: int, force: bool = False) -> list[NewsSource]:
    last_by_host: dict[str, datetime] = {}
    for x in sources:
        if x.kind == "rss" and x.last_checked_at:
            h = rss.host_of(x.url)
            last_by_host[h] = max(last_by_host.get(h, x.last_checked_at), x.last_checked_at)
    out = []
    for x in sources:
        if not x.active:
            continue
        if not force and x.last_checked_at and \
                (now_utc - x.last_checked_at).total_seconds() < effective_interval(x, now_local):
            continue
        if x.kind == "rss":
            h = rss.host_of(x.url)
            last = last_by_host.get(h)
            if last and (now_utc - last).total_seconds() < host_gap:
                continue
            last_by_host[h] = now_utc  # shu turda shu saytga boshqa so'rov yo'q
        out.append(x)
    return out


def store_items(s, src: NewsSource, items: list[RawItem], now_utc: datetime) -> int:
    known_ext = set(s.execute(select(NewsItem.external_id).where(NewsItem.source_id == src.id)).scalars())
    n = 0
    for it in items:
        if it.external_id in known_ext:
            continue
        h = content_hash(it.title, it.url)
        if s.execute(select(NewsItem.id).where(NewsItem.content_hash == h)).first():
            continue
        s.add(NewsItem(source_id=src.id, external_id=it.external_id, url=it.url, title=it.title,
                       snippet=it.snippet, lang=it.lang or detect_lang(it.title) or src.lang,
                       published_at=it.published_at, collected_at=now_utc, content_hash=h,
                       fact_number=it.fact_number, organization_id=it.organization_id, status="new"))
        known_ext.add(it.external_id)
        n += 1
    return n


def _fetch(src: NewsSource, settings: Settings, oclient, http: httpx.Client,
           now_local: datetime) -> tuple[list[RawItem], dict]:
    meta: dict = {}
    if src.kind == "openinfo_facts":
        # oxirgi tekshiruvdan biroz oldinroq (kechikkan e'lonlar uchun), birinchi marta — 2 kun
        since = (now_local - timedelta(days=2)) if not src.last_success_at else \
            (src.last_success_at + timedelta(hours=5) - timedelta(hours=6))
        return oi.facts_since(oclient.sf, oclient.client, since), meta
    if src.kind in ("openinfo_news", "openinfo_analytics"):
        return oi.uzse_feed(oclient.client, src.url), meta
    if src.kind == "rss":
        if not rss.robots_allowed(http, src.url, settings.user_agent):
            raise PermissionError("robots.txt bu manzilni taqiqlaydi")
        res = rss.fetch_feed(http, src.url, src.etag, src.last_modified, src.lang)
        meta.update(etag=res.etag, last_modified=res.last_modified, not_modified=res.not_modified)
        return res.items, meta
    raise ValueError(f"noma'lum manba turi: {src.kind}")


class _OI:
    def __init__(self, sf, settings):
        self.sf, self.settings, self._client = sf, settings, None

    @property
    def client(self):
        if self._client is None:
            from uzma.clients.openinfo import OpenInfoClient

            self._client = OpenInfoClient(self.settings)
        return self._client

    def close(self):
        if self._client is not None:
            self._client.close()


def collect(sf, settings: Settings, only: list[str] | None = None, force: bool = False,
            transport: httpx.BaseTransport | None = None, oclient=None) -> dict:
    seed_sources(sf)
    now_utc = utcnow()
    now_local = datetime.now(TASHKENT).replace(tzinfo=None)
    with sf() as s:
        sources = list(s.execute(select(NewsSource)).scalars())
        s.expunge_all()
    if only:
        sources = [x for x in sources if x.key in only]
    todo = due_sources(sources, now_utc, now_local, settings.news_min_host_interval_seconds, force)
    stats: dict = {"checked": [], "new": 0, "errors": {}, "not_modified": [], "disabled": []}
    oi_wrap = oclient or _OI(sf, settings)
    with httpx.Client(headers={"User-Agent": settings.user_agent}, timeout=20, follow_redirects=True,
                      transport=transport) as http:
        for src in todo:
            err = None
            items: list[RawItem] = []
            meta: dict = {}
            try:
                items, meta = _fetch(src, settings, oi_wrap, http, now_local)
            except Exception as e:  # noqa: BLE001 — bitta manba xatosi boshqalarini to'xtatmasin
                err = f"{type(e).__name__}: {e}"[:400]
                log.warning("Manba %s xato: %s", src.key, err)
            with sf.begin() as s:
                x = s.get(NewsSource, src.id)
                x.last_checked_at = now_utc
                if err:
                    x.consecutive_errors = (x.consecutive_errors or 0) + 1
                    x.last_error = err
                    stats["errors"][src.key] = err
                    if x.consecutive_errors >= MAX_ERRORS:
                        x.active = False
                        x.disabled_reason = f"{MAX_ERRORS} marta ketma-ket xato: {err}"[:255]
                        x.disabled_at = now_utc
                        stats["disabled"].append(src.key)
                    continue
                x.consecutive_errors, x.last_error, x.last_success_at = 0, None, now_utc
                if meta.get("etag"):
                    x.etag = meta["etag"]
                if meta.get("last_modified"):
                    x.last_modified = meta["last_modified"]
                if meta.get("not_modified"):
                    stats["not_modified"].append(src.key)
                n = store_items(s, x, items, now_utc)
                stats["new"] += n
                stats["checked"].append(f"{src.key}:{n}")
    if oclient is None:
        oi_wrap.close()
    return stats
