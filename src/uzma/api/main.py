"""FastAPI: dashboard (Next.js) va kelajakdagi mobil ilova uchun.

Brauzer openinfo.uz ga to'g'ridan-to'g'ri murojaat qilmaydi: hamma ma'lumot shu yerda,
bizning bazadan beriladi. Ishga tushirish: `uzma api` (default 127.0.0.1:8000).
"""

from __future__ import annotations

import math
import threading
from datetime import timedelta

import numpy as np
import pandas as pd
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from uzma import __version__
from uzma import watchlist as wl
from uzma.analytics.forecast import forecast
from uzma.analytics.market import compute_metrics, top_liquid
from uzma.analytics.screener import CRITERIA, FILTER_ALIASES, FilterError, apply_filters, score
from uzma.config import get_settings
from uzma.database import make_engine, make_session_factory, upgrade_db
from uzma.ingest.trades import load_bars
from uzma.models.db import DailyBar, IngestRun, Security
from uzma.service import add_fundamentals, org_details, resolve_security

DISCLAIMER = (
    "Bu platforma faqat ma'lumot va o'rganish uchun. Investitsiya maslahati emas. Aksiyalar narxi "
    "tushishi mumkin va siz pulingizning bir qismini yoki hammasini yo'qotishingiz mumkin. "
    "Ma'lumotlar manbasi: openinfo.uz. Qaror qabul qilishdan oldin litsenziyalangan broker yoki "
    "maslahatchi bilan maslahatlashing."
)

app = FastAPI(title="UZ Market Analyzer API", version=__version__)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000"], allow_methods=["GET"])

_state: dict = {}
_lock = threading.Lock()
_cache: dict = {"key": None}


def _factory():
    """Baza ulanishi birinchi so'rovda yaratiladi (import paytida emas)."""
    if "sf" not in _state:
        engine = make_engine()
        upgrade_db(engine)
        _state["sf"] = make_session_factory(engine)
    return _state["sf"]


def _sf():
    return _factory()()


def _clean(v):
    if isinstance(v, (float, np.floating)):
        return None if math.isnan(v) or math.isinf(v) else float(v)
    if isinstance(v, np.integer):
        return int(v)
    if isinstance(v, np.bool_):
        return bool(v)
    if isinstance(v, (pd.Timestamp,)):
        return v.date().isoformat()
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


def records(df: pd.DataFrame) -> list[dict]:
    return [{k: _clean(v) for k, v in row.items()} for row in df.to_dict(orient="records")]


def snapshot() -> dict:
    """Ko'rsatkichlar keshi: yangi yuklash bo'lmaguncha qayta hisoblanmaydi."""
    with _sf() as s:
        # yangi yuklash yoki `rebuild-bars` dan keyin kesh yangilanadi
        key = (s.scalar(select(func.max(IngestRun.id))),
               s.scalar(select(func.count()).select_from(DailyBar)),
               s.scalar(select(func.sum(DailyBar.trades_count))))
    with _lock:
        if _cache["key"] == key and key[0] is not None:
            return dict(_cache)  # nusxa: boshqa so'rov keshni yangilasa ham bu versiya o'zgarmaydi
        with _sf() as s:
            bars = load_bars(s)
            secs = pd.DataFrame(
                s.execute(select(Security.isin, Security.ticker, Security.short_name,
                                 Security.full_name, Security.stock_type, Security.market_id)).all(),
                columns=["isin", "ticker", "short_name", "full_name", "stock_type", "market_id"])
            last_run = s.scalar(select(func.max(IngestRun.finished_at)).where(IngestRun.status == "ok"))
        if bars.empty:
            _cache.update(key=key, bars=bars, secs=secs, metrics=None, as_of=None, last_run=last_run)
            return dict(_cache)
        as_of = bars.loc[bars["traded"], "date"].max()
        stk = set(secs.loc[secs["market_id"] == "STK", "isin"])
        bars = bars[bars["isin"].isin(stk)]
        metrics = score(compute_metrics(bars, as_of.date()))
        metrics = metrics.merge(secs, on="isin", how="left")
        with _sf() as s:
            metrics = add_fundamentals(s, metrics, as_of.date())
        metrics = _add_forecasts(metrics, bars)
        _cache.update(key=key, bars=bars, secs=secs, metrics=metrics, as_of=as_of, last_run=last_run)
        return dict(_cache)


FC_HORIZON = 20


def _add_forecasts(metrics: pd.DataFrame, bars: pd.DataFrame) -> pd.DataFrame:
    """Reyting jadvali uchun: likvid qog'ozlar bo'yicha 20 savdo kunlik oraliq (tajriba)."""
    traded = bars[bars["traded"] & bars["close"].notna()].sort_values("date")
    closes = {isin: g["close"] for isin, g in traded.groupby("isin")}
    out = []
    for r in metrics.itertuples():
        fc = None
        if r.eligible and r.isin in closes:
            fc = forecast(closes[r.isin], FC_HORIZON, r.traded_share_30)
        out.append({"isin": r.isin,
                    "fc_prob_up": fc.prob_up if fc else np.nan,
                    "fc_low": fc.low if fc else np.nan,
                    "fc_median": fc.median if fc else np.nan,
                    "fc_high": fc.high if fc else np.nan,
                    "fc_reliable": bool(fc.reliable) if fc else False,
                    "fc_hit_rate": (fc.backtest_hit_rate if fc and fc.backtest_hit_rate is not None
                                    else np.nan)})
    return metrics.merge(pd.DataFrame(out), on="isin", how="left")


def _meta(snap: dict) -> dict:
    st = get_settings()
    return {"as_of": _clean(snap["as_of"]) if snap["as_of"] is not None else None,
            "last_update_utc": _clean(snap["last_run"]) if snap["last_run"] else None,
            "source": "openinfo.uz", "disclaimer": DISCLAIMER,
            "macro": {"policy_rate": st.cbu_policy_rate, "policy_rate_date": st.cbu_policy_rate_date,
                      "inflation": st.inflation_rate, "deposit_rate": st.bank_deposit_rate}}


def _obj(o) -> dict:
    return {c.name: _clean(getattr(o, c.name)) for c in o.__table__.columns}


def _require(snap: dict) -> pd.DataFrame:
    if snap["metrics"] is None:
        raise HTTPException(503, "Bazada ma'lumot yo'q. `uzma backfill` / `uzma update` ni ishga tushiring.")
    return snap["metrics"]


@app.get("/api/health")
def health():
    return {"ok": True, "version": __version__}


@app.get("/api/overview")
def overview(sessions: int = Query(90, ge=5, le=1000)):
    snap = snapshot()
    m = _require(snap)
    bars = snap["bars"]
    daily = (bars[bars["traded"]].groupby("date")
             .agg(value=("value", "sum"), trades=("trades_count", "sum"), stocks=("isin", "nunique"))
             .reset_index().sort_values("date").tail(sessions))
    liquid = m[m["traded_share_30"] >= 0.5]
    last_day = liquid[liquid["last_trade_date"] == snap["as_of"].date()]
    gainers = last_day.dropna(subset=["chg_1d"]).sort_values("chg_1d", ascending=False)
    return {
        "meta": _meta(snap),
        "stats": {"stocks": int(len(m)), "liquid_stocks": int(len(liquid)),
                  "last_session_value": _clean(daily["value"].iloc[-1]) if len(daily) else None,
                  "last_session_trades": _clean(daily["trades"].iloc[-1]) if len(daily) else None,
                  "sessions_in_db": int(bars.loc[bars["traded"], "date"].nunique())},
        "daily": records(daily),
        "top": records(top_liquid(m, 20)),
        "gainers": records(gainers.head(5)),
        "losers": records(gainers.tail(5).iloc[::-1]),
    }


@app.get("/api/stocks")
def stocks():
    snap = snapshot()
    m = _require(snap)
    return {"meta": _meta(snap),
            "forecast_horizon": FC_HORIZON,
            "criteria": [{"key": k, "weight": w, "name": n, "note": note}
                         for k, (w, n, note) in CRITERIA.items()],
            "stocks": records(m.sort_values("avg_daily_value_30", ascending=False))}


@app.get("/api/stocks/{key}")
def stock(key: str, horizon: int = Query(20, ge=5, le=120)):
    snap = snapshot()
    m = _require(snap)
    row = m[(m["isin"] == key) | (m["ticker"].str.upper() == key.upper())]
    if row.empty:
        raise HTTPException(404, "Qog'oz topilmadi")
    r = row.iloc[0]
    bars = snap["bars"]
    b = bars[bars["isin"] == r["isin"]].sort_values("date")
    traded = b[b["traded"] & b["close"].notna()]
    since = snap["as_of"] - timedelta(days=730)
    fc = forecast(traded["close"], horizon, r["traded_share_30"] or 0)
    fund = None
    org_id = r.get("organization_id")
    if org_id is not None and not pd.isna(org_id):
        with _sf() as s:
            d = org_details(s, int(org_id))
            fund = {"organization": _obj(d["organization"]) if d["organization"] else None,
                    "financials": [_obj(f) for f in d["financials"]],
                    "dividends": [_obj(x) for x in d["dividends"]],
                    "facts": [_obj(x) for x in d["facts"]]}
    return {
        "meta": _meta(snap),
        "stock": {k: _clean(v) for k, v in r.items()},
        # grafik uchun faqat savdo bo'lgan kunlar narxi; hajm uchun barcha sessiyalar
        "bars": records(b[b["date"] >= since][["date", "open", "high", "low", "close", "volume",
                                                  "value", "trades_count", "traded"]]),
        "forecast": fc.to_dict() if fc else None,
        "fundamentals": fund,
        "events": wl.stock_events(_factory(), r["isin"],
                                  None if org_id is None or pd.isna(org_id) else int(org_id),
                                  r.get("stock_type"), since.date()),
        "watched": r["isin"] in wl.watch_isins(_factory(), get_settings()),
    }


FILTER_QUERY = Query(default=[], description="Masalan: dy>10%, liq>=50000000, pe<8")


@app.get("/api/screener")
def screener(f: list[str] = FILTER_QUERY):
    snap = snapshot()
    m = _require(snap)
    try:
        res = apply_filters(m, f)
    except FilterError as e:
        raise HTTPException(400, str(e)) from e
    return {"meta": _meta(snap), "filters": f, "aliases": FILTER_ALIASES, "count": int(len(res)),
            "stocks": records(res.sort_values("avg_daily_value_30", ascending=False))}


# --- tavsiyalar (tajriba) -----------------------------------------------------------------------
REC_NOTE = ("Bu ro'yxat \"sotib oling\" degani emas. O'tgan oydagi o'sish keyingi oyda takrorlanishi shart "
            "emas. Har bir usul yonida uning o'tmishdagi haqiqiy natijasi ko'rsatilgan: "
            "shunga qarab baholang. "
            "Investitsiya maslahati emas.")
REC_LIMIT = 12
_rec_cache: dict = {"key": None, "value": None}


def _bars_out(b: pd.DataFrame, n: int = 80) -> list[dict]:
    t = b[b["traded"] & b["close"].notna()].sort_values("date").tail(n)
    pairs = zip(t["date"], t["close"], strict=True)
    return [{"date": d.date().isoformat(), "close": float(c), "traded": True, "open": None, "high": None,
             "low": None, "volume": 0, "value": 0, "trades_count": 0} for d, c in pairs]


def _stock_card(r: pd.Series, bars: pd.DataFrame, per_stock: dict) -> dict:
    b = bars[bars["isin"] == r["isin"]]
    traded = b[b["traded"] & b["close"].notna()].sort_values("date")
    fc = forecast(traded["close"], FC_HORIZON, r["traded_share_30"] or 0)
    keys = ["isin", "ticker", "short_name", "full_name", "stock_type", "last_close", "last_trade_date",
            "chg_1w", "chg_1m", "chg_1y", "avg_daily_value_30", "traded_share_30", "volatility_1y",
            "max_drawdown_1y", "dividend_yield", "pe", "pb", "trend_1m", "trend_r2", "up_days_1m",
            "trend_points", "growth_score", "rs_rank", "ret_3m", "ret_6m"]
    return {"stock": {k: _clean(r.get(k)) for k in keys},
            "forecast": fc.to_dict() if fc else None,
            "check": per_stock.get(r["isin"]),
            "bars": _bars_out(b)}


@app.get("/api/recommendations")
def recommendations():
    from uzma.analytics.outlook import (
        evaluate_forecasts,
        market_breadth,
        momentum_persistence,
        relative_strength,
        trend_table,
    )

    snap = snapshot()
    m = _require(snap)
    if _rec_cache["key"] == snap["key"] and _rec_cache["value"] is not None:
        return _rec_cache["value"]
    bars, as_of = snap["bars"], snap["as_of"]
    tt = trend_table(bars, as_of)
    e = m[m["eligible"].fillna(False).astype(bool)].merge(tt, on="isin", how="left")
    e = e.merge(relative_strength(bars, list(e["isin"])), on="isin", how="left")
    names = dict(zip(m["isin"], m["ticker"].fillna(m["isin"]), strict=False))
    check = evaluate_forecasts(bars, list(e["isin"]), FC_HORIZON)
    per_stock = check.pop("per_stock")
    growing = e[e["steady"].fillna(False).astype(bool)].sort_values("growth_score", ascending=False)
    falling = e[e["trend_1m"].lt(0) & e["trend_r2"].ge(0.5)].sort_values("growth_score").head(6)
    out = {
        "meta": _meta(snap), "note": REC_NOTE, "horizon": FC_HORIZON,
        "universe": int(len(e)), "steady_count": int(len(growing)),
        "method_check": check,
        "momentum": momentum_persistence(bars, names, get_settings().ml_commission_pct),
        "breadth": market_breadth(bars),
        "growing": [_stock_card(r, bars, per_stock) for _, r in growing.head(REC_LIMIT).iterrows()],
        "falling": [{k: _clean(r.get(k)) for k in ("isin", "ticker", "short_name", "chg_1m", "trend_1m",
                                                    "trend_r2")} for _, r in falling.iterrows()],
    }
    _rec_cache.update(key=snap["key"], value=out)  # aynan hisoblangan versiya kaliti bilan
    return out


_strat_cache: dict = {"key": None, "value": None}


@app.get("/api/strategies")
def strategies():
    """Mashhur strategiyalarning UZ bozoridagi halol sinovi (awesome-claude-trading asosida)."""
    from uzma.analytics.strategies import run_all

    snap = snapshot()
    m = _require(snap)
    if _strat_cache["key"] == snap["key"] and _strat_cache["value"] is not None:
        return _strat_cache["value"]
    res = run_all(snap["bars"], get_settings().ml_commission_pct)
    info = m.set_index("isin")
    keys = ("isin", "ticker", "short_name", "last_close", "chg_1m", "chg_1y", "traded_share_30",
            "avg_daily_value_30", "volatility_1y")
    for s in res["strategies"]:
        s["current"] = [{k: _clean(info.loc[i].get(k)) if k != "isin" else i for k in keys}
                        for i in s.get("current", []) if i in info.index]
    out = {"meta": _meta(snap), **res}
    _strat_cache.update(key=snap["key"], value=out)
    return out


# --- kuzatuv ro'yxati (3-bosqich) ----------------------------------------------------------------
class WatchIn(BaseModel):
    key: str = Field(min_length=1, max_length=16, description="Ticker yoki ISIN")


@app.get("/api/watchlist")
def watchlist():
    snap = snapshot()
    m = _require(snap)
    st = get_settings()
    isins = wl.watch_isins(_factory(), st)
    rows = m[m["isin"].isin(isins)].sort_values("ticker")
    return {"meta": _meta(snap), "telegram_linked": st.admin_chat_id is not None,
            "max": wl.MAX_WATCH, "stocks": records(rows)}


def _watch_key(snap: dict, key: str) -> str:
    sec = resolve_security(snap["metrics"], key)  # faqat aksiyalar (STK)
    if sec is None:
        raise HTTPException(404, f"«{key}» topilmadi. Ticker (masalan HMKB) yoki ISIN yozing.")
    return sec["isin"]


@app.post("/api/watchlist")
def watchlist_add(body: WatchIn):
    snap = snapshot()
    _require(snap)
    isin = _watch_key(snap, body.key)
    try:
        added = wl.add(_factory(), get_settings(), isin)
    except ValueError as e:
        raise HTTPException(422, str(e)) from e
    return {"isin": isin, "added": added}


@app.post("/api/watchlist/remove")
def watchlist_remove(body: WatchIn):
    snap = snapshot()
    _require(snap)
    isin = _watch_key(snap, body.key)
    return {"isin": isin, "removed": wl.remove(_factory(), get_settings(), isin)}


@app.get("/api/status")
def status():
    with _sf() as s:
        rows = s.execute(
            select(IngestRun.endpoint, IngestRun.status, func.count(), func.max(IngestRun.finished_at),
                   func.min(IngestRun.target_date), func.max(IngestRun.target_date))
            .group_by(IngestRun.endpoint, IngestRun.status)).all()
        errors = s.execute(select(IngestRun.endpoint, IngestRun.target_date, IngestRun.error,
                                  IngestRun.finished_at)
                           .where(IngestRun.status == "error").order_by(IngestRun.id.desc()).limit(10)).all()
    return {
        "runs": [dict(endpoint=e, status=st, count=n, last=_clean(last), date_from=_clean(d0),
                      date_to=_clean(d1)) for e, st, n, last, d0, d1 in rows],
        "errors": [dict(endpoint=e, date=_clean(d), error=err, at=_clean(at)) for e, d, err, at in errors],
    }


# --- yangiliklar (4.5-bosqich) ------------------------------------------------------------------
class LabelIn(BaseModel):
    relevant: bool | None = None
    category: str | None = None
    impact: str | None = None
    importance: int | None = Field(None, ge=1, le=5)
    isins: list[str] | None = None
    analysis_correct: bool | None = None


NEWS_NOTE = "Avtomatik tahlil — xato bo'lishi mumkin. Investitsiya maslahati emas."


@app.get("/api/news")
def news(isin: str | None = None, category: str | None = None, impact: str | None = None,
         min_importance: int | None = Query(None, ge=1, le=5), source: str | None = None,
         all: bool = False, days: int = Query(14, ge=1, le=365),  # noqa: A002
         limit: int = Query(50, ge=1, le=200), offset: int = Query(0, ge=0)):
    from uzma.news import service as ns

    res = ns.list_news(_factory(), isin=isin, category=category, impact=impact, min_importance=min_importance,
                       relevant=None if all else True, source=source, days=days, limit=limit, offset=offset)
    res["note"] = NEWS_NOTE
    res["sources"] = ns.source_status(_factory())
    return res


@app.get("/api/news/label-queue")
def news_label_queue(limit: int = Query(20, ge=1, le=100)):
    from uzma.news import service as ns

    res = ns.label_queue(_factory(), limit)
    res["min_labels"] = get_settings().news_min_user_labels
    return res


@app.post("/api/news/{news_id}/label")
def news_label(news_id: int, body: LabelIn):
    from uzma.news import service as ns

    try:
        return ns.save_label(_factory(), news_id, **body.model_dump())
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(422, str(e)) from e


# --- ML tajriba (5-bosqich) ---------------------------------------------------------------------
ML_NOTE = ("Tajriba: statistik model o'tmish ma'lumotida sinalgan. Bu kelajakni bilish emas va "
           "investitsiya maslahati emas. O'tgan natija kelajakdagi natijani kafolatlamaydi.")


@app.get("/api/ml")
def ml_report():
    from datetime import date as _date

    from uzma.ml.experiment import load_report

    st = get_settings()
    with _sf() as s:
        first, last, n = s.execute(select(func.min(DailyBar.date), func.max(DailyBar.date),
                                          func.count(func.distinct(DailyBar.date)))
                                   .where(DailyBar.traded.is_(True))).one()
    start = _date.fromisoformat(st.history_start)
    progress = None
    if first and last:  # bayramlar hisobga olinmagan ish kunlari bo'yicha taxminiy ulush
        expected = int(np.busday_count(start, last)) or 1
        progress = round(min(1.0, n / (expected * 0.96)), 3)
    return {"report": load_report(st.ml_dir), "note": ML_NOTE, "disclaimer": DISCLAIMER,
            "history": {"target_start": st.history_start, "first": _clean(first),
                        "last": _clean(last), "sessions": n, "progress": progress}}
