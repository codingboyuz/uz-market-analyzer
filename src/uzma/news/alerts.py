"""Yangiliklar bo'yicha Telegram ogohlantirishlari va kunlik hisobot bo'limi.

* Kuzatuvdagi kompaniya haqidagi yangilik, muhimligi ≥ `news_alert_importance` — darhol.
* Rasmiy faktlar: muhimligi ≥ chegaradan bo'lsa darhol, qolganlari kunlik hisobotda.
* O'chirilgan manbalar (3 marta ketma-ket xato) — adminga.
"""

from __future__ import annotations

import html
from datetime import datetime, timedelta

from sqlalchemy import select

from uzma.alerts.rules import Alert, utc_to_tashkent_naive
from uzma.models.db import NewsAnalysis, NewsEntity, NewsItem, NewsSource
from uzma.news.rules import FACT_RULES
from uzma.news.schema import CATEGORY_UZ

AUTO_NOTE = "Avtomatik tahlil — xato bo'lishi mumkin. Investitsiya maslahati emas."
NEWS_MAX_AGE = timedelta(days=2)


def fact_importance(fact_number: int | None) -> int:
    return FACT_RULES.get(fact_number or 0, ("boshqa", "neytral", 2))[2]


def news_message(tickers: str, item: NewsItem, a: NewsAnalysis, source_name: str) -> str:
    e = html.escape
    when = utc_to_tashkent_naive(item.published_at or item.collected_at).strftime("%Y-%m-%d %H:%M")
    link = f'\n<a href="{e(item.url)}">Asl manba</a>' if item.url else ""
    return (f"🗞 <b>{e(tickers)}</b>: {e(CATEGORY_UZ.get(a.category, a.category))} "
            f"({e(source_name)}, {when})\n<b>{e(item.title)}</b>\n{e(a.summary_uz or '')}\n"
            f"Ta'sir: {e(a.impact)}, muhimlik {a.importance}/5, ishonch {round(float(a.confidence) * 100)}%"
            f"{link}\n<i>{AUTO_NOTE}</i>")


def _watched(watch_items, org_of: dict) -> dict[int, dict[int, datetime]]:
    out: dict[int, dict[int, datetime]] = {}
    for w in watch_items:
        o = org_of.get(w.isin)
        if o is None or o != o:
            continue
        since = w.created_at  # UTC
        prev = out.setdefault(w.chat_id, {}).get(int(o))
        out[w.chat_id][int(o)] = min(prev, since) if prev else since
    return out


def news_alerts(sf, settings, watch_items, org_of: dict, tickers_of: dict, now_utc: datetime) -> list[Alert]:
    watched = _watched(watch_items, org_of)
    if not watched:
        return []
    with sf() as s:
        rows = s.execute(
            select(NewsItem, NewsAnalysis, NewsSource.name)
            .join(NewsAnalysis, NewsAnalysis.news_id == NewsItem.id)
            .join(NewsSource, NewsSource.id == NewsItem.source_id)
            .where(NewsItem.fact_number.is_(None), NewsAnalysis.relevant.is_(True),
                   NewsAnalysis.importance >= settings.news_alert_importance,
                   NewsItem.collected_at >= now_utc - NEWS_MAX_AGE)).all()
        ids = [r[0].id for r in rows]
        ents: dict[int, set[int]] = {}
        for e in s.execute(select(NewsEntity).where(NewsEntity.news_id.in_(ids),
                                                    NewsEntity.confidence >= 0.8)).scalars():
            if e.organization_id:
                ents.setdefault(e.news_id, set()).add(e.organization_id)
        s.expunge_all()
    out = []
    for chat, orgs in watched.items():
        for item, a, src in rows:
            hit = [o for o in ents.get(item.id, ()) if o in orgs and item.collected_at >= orgs[o]]
            if hit:
                t = ", ".join(sorted({x for o in hit for x in tickers_of.get(o, [])}))
                out.append(Alert(chat, "news", f"news:{item.id}", news_message(t, item, a, src)))
    return out


def news_for_summary(sf, org_ids: set[int], start_utc: datetime, limit: int = 5) -> list[tuple]:
    """Kunlik hisobot uchun: kuzatuvdagi kompaniyalar haqidagi bugungi (fakt bo'lmagan) yangiliklar."""
    if not org_ids:
        return []
    with sf() as s:
        rows = s.execute(
            select(NewsItem.title, NewsAnalysis.impact, NewsAnalysis.importance, NewsEntity.organization_id)
            .join(NewsAnalysis, NewsAnalysis.news_id == NewsItem.id)
            .join(NewsEntity, NewsEntity.news_id == NewsItem.id)
            .where(NewsItem.fact_number.is_(None), NewsItem.collected_at >= start_utc,
                   NewsAnalysis.relevant.is_(True), NewsEntity.organization_id.in_(org_ids),
                   NewsEntity.confidence >= 0.8)
            .order_by(NewsAnalysis.importance.desc(), NewsItem.collected_at.desc())).all()
    seen, out = set(), []
    for r in rows:
        if r.title not in seen:
            seen.add(r.title)
            out.append(tuple(r))
    return out[:limit]


def disabled_source_alerts(sf, admin: int | None) -> list[Alert]:
    if admin is None:
        return []
    with sf() as s:
        bad = s.execute(select(NewsSource).where(NewsSource.active.is_(False),
                                                 NewsSource.disabled_at.is_not(None))).scalars().all()
        return [Alert(admin, "admin", f"admin:news_src:{x.key}:{x.disabled_at:%Y%m%d%H%M}",
                      f"⚠️ <b>Yangilik manbasi o'chirildi:</b> {html.escape(x.name)}\n"
                      f"{html.escape(x.disabled_reason or '')}\n"
                      f"Qayta yoqish: <code>uzma news source {x.key} --enable</code>") for x in bad]
