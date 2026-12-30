"""Dashboard kuzatuv ro'yxati va aksiya grafigi uchun hodisalar.

Dashboard bitta foydalanuvchili (Caddy login). Uning kuzatuv ro'yxati = admin Telegram chatining
ro'yxati: dashboardda qo'shilgan qog'oz bo'yicha Telegram ogohlantirishlari ham keladi.
Admin chat sozlanmagan bo'lsa ro'yxat `chat_id=0` da saqlanadi (xabar yuborilmaydi).
"""

from __future__ import annotations

from datetime import date, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError

from uzma.config import Settings
from uzma.database import utcnow
from uzma.models.db import Dividend, Fact, NewsAnalysis, NewsEntity, NewsItem, NewsSource, WatchItem

MAX_WATCH = 50
DASHBOARD_CHAT = 0
FACT_MIN_IMPORTANCE = 3  # grafikda faqat muhimroq faktlar (har kungi kichik e'lonlar emas)
NEWS_MIN_IMPORTANCE = 4


def owner_chat(settings: Settings) -> int:
    return settings.admin_chat_id or DASHBOARD_CHAT


def watch_isins(sf, settings: Settings) -> list[str]:
    chat = owner_chat(settings)
    with sf() as s:
        return list(s.scalars(select(WatchItem.isin).where(WatchItem.chat_id == chat)
                              .order_by(WatchItem.created_at)))


def add(sf, settings: Settings, isin: str) -> bool:
    """True: qo'shildi, False: avval bor edi. Limitdan oshsa ValueError."""
    chat = owner_chat(settings)
    with sf() as s:
        exists = s.scalar(select(func.count()).select_from(WatchItem)
                          .where(WatchItem.chat_id == chat, WatchItem.isin == isin))
        if exists:  # ro'yxat to'la bo'lsa ham bu limit xatosi emas
            return False
        n = s.scalar(select(func.count()).select_from(WatchItem).where(WatchItem.chat_id == chat))
        if n >= MAX_WATCH:
            raise ValueError(f"Ko'pi bilan {MAX_WATCH} ta qog'oz kuzatish mumkin.")
    try:
        with sf.begin() as s:
            s.add(WatchItem(chat_id=chat, isin=isin, created_at=utcnow()))
    except IntegrityError:
        return False
    return True


def remove(sf, settings: Settings, isin: str) -> bool:
    with sf.begin() as s:
        n = s.execute(delete(WatchItem).where(WatchItem.chat_id == owner_chat(settings),
                                              WatchItem.isin == isin)).rowcount
    return bool(n)


def _day(dt: datetime | date | None, utc: bool = False) -> str | None:
    """Toshkent sanasi. Fakt/dividend `pub_date` openinfo'dan mahalliy vaqtda keladi;
    yangiliklar `published_at`/`collected_at` esa UTC (utc=True)."""
    if dt is None:
        return None
    if isinstance(dt, datetime):
        dt = (dt + timedelta(hours=5) if utc else dt).date()
    return dt.isoformat()


def stock_events(sf, isin: str, org_id: int | None, stock_type: str | None, since: date) -> list[dict]:
    """Grafik uchun: muhim faktlar, dividend e'lonlari, muhim yangiliklar (sana bo'yicha)."""
    from uzma.news.alerts import fact_importance

    start = datetime.combine(since, datetime.min.time())
    events: list[dict] = []
    with sf() as s:
        if org_id is not None:
            for f in s.scalars(select(Fact).where(Fact.organization_id == org_id, Fact.pub_date >= start)):
                imp = fact_importance(f.fact_number)
                if imp >= FACT_MIN_IMPORTANCE:
                    events.append({"date": _day(f.pub_date), "kind": "fact", "importance": imp,
                                   "title": f.short_title or f.title or f"Fakt №{f.fact_number}",
                                   "link": f.link})
            pref = stock_type == "02"
            for d in s.scalars(select(Dividend).where(Dividend.organization_id == org_id,
                                                      Dividend.pub_date >= start)):
                amount = d.pref_amount if pref else d.common_amount
                if amount is None:
                    continue
                events.append({"date": _day(d.pub_date), "kind": "dividend", "importance": 4,
                               "title": f"Dividend: {float(amount):,.2f} so'm/aksiya".replace(",", " "),
                               "link": d.link})
        rows = s.execute(
            select(NewsItem, NewsAnalysis)
            .join(NewsAnalysis, NewsAnalysis.news_id == NewsItem.id)
            .join(NewsSource, NewsSource.id == NewsItem.source_id)
            .where(NewsItem.id.in_(select(NewsEntity.news_id).where(NewsEntity.isin == isin)),
                   NewsAnalysis.relevant.is_(True), NewsAnalysis.importance >= NEWS_MIN_IMPORTANCE,
                   NewsSource.kind != "openinfo_facts",  # faktlar yuqorida, takrorlanmasin
                   func.coalesce(NewsItem.published_at, NewsItem.collected_at)
                   >= start - timedelta(hours=5))).all()
        for item, a in rows:
            events.append({"date": _day(item.published_at or item.collected_at, utc=True), "kind": "news",
                           "importance": a.importance, "impact": a.impact, "title": item.title,
                           "link": item.url})
    return sorted((e for e in events if e["date"]), key=lambda e: (e["date"], -e["importance"]))
