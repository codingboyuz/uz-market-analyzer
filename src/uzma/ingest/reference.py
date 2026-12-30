"""Ma'lumotnoma yangilash: qog'ozlar ro'yxati (stock-screener) va valyuta kurslari (CBU)."""

from __future__ import annotations

import logging

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from uzma.clients import cbu
from uzma.clients.openinfo import OpenInfoClient
from uzma.database import utcnow
from uzma.models.db import FxRate, IngestRun, Security
from uzma.models.schemas import ScreenerRecord, parse_many

log = logging.getLogger(__name__)


def _run(session: Session, endpoint: str, started, records: int, status="ok", error=None):
    session.add(IngestRun(kind="update", endpoint=endpoint, started_at=started,
                          finished_at=utcnow(), status=status, records=records, error=error))


def refresh_securities(sf: sessionmaker[Session], client: OpenInfoClient) -> int:
    started = utcnow()
    rows, _ = client.stock_screener()
    records, _ = parse_many(ScreenerRecord, rows)
    with sf.begin() as session:
        for r in records:
            sec = session.get(Security, r.isin_code) or Security(isin=r.isin_code)
            session.add(sec)
            sec.ticker = r.ticker or sec.ticker
            sec.short_name = r.issuer_short_name or sec.short_name
            sec.stock_type = r.stock_type or sec.stock_type
            sec.market_id = r.market_id or sec.market_id
            sec.tin = r.tin or sec.tin
            sec.listing_status = "listed"
            sec.updated_at = utcnow()
        _run(session, "iuzse/stock-screener", started, len(records))
    return len(records)


def refresh_fx(sf: sessionmaker[Session], transport=None) -> int:
    started = utcnow()
    try:
        rates = cbu.fetch_rates(transport=transport)
    except Exception as e:  # noqa: BLE001 — valyuta kursi asosiy oqimni to'xtatmasin
        log.warning("CBU kurslari olinmadi: %r", e)
        with sf.begin() as session:
            _run(session, "cbu/json", started, 0, "error", repr(e)[:2000])
        return 0
    with sf.begin() as session:
        for r in rates:
            session.merge(FxRate(date=r.Date, currency=r.Ccy, rate=r.Rate, nominal=r.Nominal))
        _run(session, "cbu/json", started, len(rates))
    return len(rates)


def backfill_fx(
    sf: sessionmaker[Session], start, end=None, currency: str = "USD", step_days: int = 7,
    transport=None, pause: float = 1.0,
) -> dict:
    """Valyuta kursi tarixi (ML feature uchun): har `step_days` kunda bitta so'rov, 1 so'rov/s.
    Bazada bor sanalar qayta so'ralmaydi."""
    import time
    from datetime import date as _date
    from datetime import timedelta

    import httpx

    from uzma.config import get_settings

    end = end or _date.today()
    with sf() as session:
        have = set(session.scalars(select(FxRate.date).where(FxRate.currency == currency)))
    days, d = [], start
    while d <= end:
        if not any(abs((d - h).days) <= step_days // 2 for h in have):
            days.append(d)
        d += timedelta(days=step_days)
    st = {"requested": 0, "saved": 0, "errors": 0}
    settings = get_settings()
    with httpx.Client(timeout=settings.http_timeout, headers={"User-Agent": settings.user_agent},
                      transport=transport, follow_redirects=True) as http:
        for i, day in enumerate(days):
            if i and pause:
                time.sleep(pause)
            st["requested"] += 1
            try:
                r = cbu.fetch_rate_on(http, currency, day)
            except Exception as e:  # noqa: BLE001
                log.warning("CBU %s %s: %r", currency, day, e)
                st["errors"] += 1
                continue
            if r is None:
                continue
            with sf.begin() as session:
                session.merge(FxRate(date=r.Date, currency=r.Ccy, rate=r.Rate, nominal=r.Nominal))
            st["saved"] += 1
    return st
