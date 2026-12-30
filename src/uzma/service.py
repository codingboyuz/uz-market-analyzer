"""Bazadan o'qib, bozor + fundamental ko'rsatkichlarni bitta jadvalga yig'ish
(CLI, API va Excel hisobot shu yerdan foydalanadi)."""

from __future__ import annotations

from datetime import date, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from uzma.analytics.fundamental import compute_fundamentals
from uzma.config import Settings, get_settings
from uzma.models.db import Dividend, Fact, Financial, MarketKpi, Organization, Security


def _df(session: Session, cols: list, names: list[str]) -> pd.DataFrame:
    return pd.DataFrame(session.execute(select(*cols)).all(), columns=names)


def load_fundamental_inputs(session: Session) -> dict[str, pd.DataFrame]:
    return {
        "securities": _df(session, [Security.isin, Security.organization_id, Security.stock_type,
                                    Security.shares_outstanding, Security.shares_source],
                          ["isin", "organization_id", "stock_type", "shares_outstanding", "shares_source"]),
        "financials": _df(session, [Financial.organization_id, Financial.period_end, Financial.form,
                                    Financial.revenue, Financial.net_profit, Financial.prev_net_profit,
                                    Financial.total_assets, Financial.equity, Financial.liabilities,
                                    Financial.pub_date, Financial.report_id],
                          ["organization_id", "period_end", "form", "revenue", "net_profit",
                           "prev_net_profit", "total_assets", "equity", "liabilities", "pub_date",
                           "report_id"]),
        "kpis": _df(session, [MarketKpi.isin, MarketKpi.organization_id, MarketKpi.market_cap,
                              MarketKpi.ttm_earnings, MarketKpi.ttm_cutoff, MarketKpi.total_equity,
                              MarketKpi.fetched_at],
                    ["isin", "organization_id", "market_cap", "ttm_earnings", "ttm_cutoff",
                     "total_equity", "fetched_at"]),
        "dividends": _df(session, [Dividend.id, Dividend.organization_id, Dividend.pub_date,
                                   Dividend.decision_date, Dividend.common_amount,
                                   Dividend.common_percent, Dividend.common_start, Dividend.common_end,
                                   Dividend.pref_amount, Dividend.pref_percent, Dividend.pref_start,
                                   Dividend.pref_end, Dividend.link],
                         ["id", "organization_id", "pub_date", "decision_date", "common_amount",
                          "common_percent", "common_start", "common_end", "pref_amount",
                          "pref_percent", "pref_start", "pref_end", "link"]),
        "organizations": _df(session, [Organization.id, Organization.kind, Organization.inn,
                                       Organization.web_site],
                             ["id", "kind", "inn", "web_site"]),
    }


def add_fundamentals(
    session: Session, metrics: pd.DataFrame, as_of: date, settings: Settings | None = None
) -> pd.DataFrame:
    """`metrics` (bozor ko'rsatkichlari) ga fundamental ustunlarni qo'shadi."""
    settings = settings or get_settings()
    inp = load_fundamental_inputs(session)
    fund = compute_fundamentals(
        inp["securities"], metrics[["isin", "last_close"]], inp["financials"], inp["kpis"],
        inp["dividends"], inp["organizations"], as_of,
        settings.cbu_policy_rate, settings.inflation_rate)
    return metrics.merge(fund, on="isin", how="left")


def org_details(session: Session, org_id: int, limit_facts: int = 30) -> dict:
    fin = session.execute(select(Financial).where(Financial.organization_id == org_id)
                          .order_by(Financial.period_end.desc())).scalars().all()
    divs = session.execute(select(Dividend).where(Dividend.organization_id == org_id)
                           .order_by(Dividend.pub_date.desc())).scalars().all()
    facts = session.execute(select(Fact).where(Fact.organization_id == org_id)
                            .order_by(Fact.pub_date.desc()).limit(limit_facts)).scalars().all()
    org = session.get(Organization, org_id)
    return {"organization": org, "financials": fin, "dividends": divs, "facts": facts}


# --- bozor holati (bot, ogohlantirishlar, kunlik hisobot uchun) ---------------------------------
_market_cache: dict = {"key": None, "value": None}


def market_state(sf, settings: Settings | None = None, use_cache: bool = True) -> dict | None:
    """{'metrics', 'bars', 'secs', 'as_of'}; metrics = bozor + fundamental + ticker/nom.
    Yangi yuklash bo'lmaguncha kesh qaytariladi."""
    from sqlalchemy import func

    from uzma.analytics.market import compute_metrics
    from uzma.ingest.trades import load_bars
    from uzma.models.db import DailyBar, IngestRun

    with sf() as s:
        # sum(trades_count): `rebuild-bars` IngestRun yozmaydi va qatorlar soni o'zgarmasligi mumkin
        key = (s.scalar(select(func.max(IngestRun.id))),
               s.scalar(select(func.count()).select_from(DailyBar)),
               s.scalar(select(func.sum(DailyBar.trades_count))))
    if use_cache and _market_cache["key"] == key and _market_cache["value"] is not None:
        return _market_cache["value"]
    with sf() as s:
        bars = load_bars(s, date.today() - timedelta(days=3 * 365 + 1))  # 29-fevralda ham ishlaydi
        secs = pd.DataFrame(s.execute(select(
            Security.isin, Security.ticker, Security.short_name, Security.stock_type,
            Security.market_id, Security.organization_id)).all(),
            columns=["isin", "ticker", "short_name", "stock_type", "market_id", "organization_id"])
    if bars.empty or not bars["traded"].any():
        return None
    stk = set(secs.loc[secs["market_id"] == "STK", "isin"])
    bars = bars[bars["isin"].isin(stk)]
    as_of = bars.loc[bars["traded"], "date"].max().date()
    metrics = compute_metrics(bars, as_of)
    with sf() as s:
        metrics = add_fundamentals(s, metrics, as_of, settings)
    metrics = metrics.merge(secs[["isin", "ticker", "short_name", "stock_type"]], on="isin", how="left")
    value = {"metrics": metrics, "bars": bars, "secs": secs, "as_of": as_of}
    _market_cache.update(key=key, value=value)
    return value


def resolve_security(secs: pd.DataFrame, key: str) -> pd.Series | None:
    """Ticker yoki ISIN bo'yicha (katta-kichik harf farqsiz)."""
    k = key.strip().upper()
    hit = secs[(secs["isin"].str.upper() == k) | (secs["ticker"].fillna("").str.upper() == k)]
    return hit.iloc[0] if len(hit) else None
