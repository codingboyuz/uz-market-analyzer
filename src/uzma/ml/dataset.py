"""ML uchun panel: (sana, qog'oz) qatorlari, feature'lar va kelajak maqsadlari.

Look-ahead bias yo'q:
* har bir feature faqat t kuni yopilishigacha ma'lum bo'lgan ma'lumotdan hisoblanadi
  (fakt — t kuni 17:00 gacha e'lon qilingan bo'lsa; dividend — e'lon sanasi bo'yicha);
* likvidlik filtri (oxirgi 250 sessiyada ≥60% kun savdo) ham har kuni faqat o'tmishdan
  hisoblanadi — kelajakda likvid bo'lib qolgan qog'ozni oldindan tanlash (survivorship) yo'q;
* maqsad: t+lag yopilishda kirish, t+lag+h yopilishda chiqish (savdo sessiyalari).
  Kirish kuni savdo bo'lmasa — signal bajarilmaydi (maqsad NaN).
Savdo bo'lmagan kunlar narxi "o'zgarmadi" deb to'ldirilmaydi; faqat pozitsiya qiymati oxirgi
ma'lum savdo narxida baholanadi (bozorda ko'rinadigan yagona narx).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import timedelta

import numpy as np
import pandas as pd
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from uzma.models.db import (
    DailyBar,
    Dividend,
    Fact,
    FxRate,
    NewsAnalysis,
    NewsEntity,
    NewsItem,
    NewsSource,
    Security,
)

FEATURES = [
    "r1", "r5", "r20", "r60", "vol20", "ts20", "ts250", "vlr", "rsi14", "d_sma20", "d_sma50",
    "mkt_r5", "mkt_r20", "rel_r20", "dow", "month", "fx_r20", "facts_30", "div_90", "dy_ann",
    "news_7", "news_imp_30", "news_tone_30",
]

FEATURE_UZ = {
    "r1": "1 kunlik daromad", "r5": "5 kunlik daromad", "r20": "20 kunlik daromad",
    "r60": "60 kunlik daromad", "vol20": "20 kunlik volatillik", "ts20": "savdo kunlari ulushi (20)",
    "ts250": "savdo kunlari ulushi (250)", "vlr": "hajm o'zgarishi (5/60 kun)", "rsi14": "RSI 14",
    "d_sma20": "SMA20 dan og'ish", "d_sma50": "SMA50 dan og'ish", "mkt_r5": "bozor 5 kunlik",
    "mkt_r20": "bozor 20 kunlik", "rel_r20": "bozorga nisbatan 20 kunlik", "dow": "hafta kuni",
    "month": "oy", "fx_r20": "dollar kursi o'zgarishi", "facts_30": "faktlar soni (30 kun)",
    "div_90": "dividend e'loni (90 kun)", "dy_ann": "e'lon qilingan dividend daromadliligi",
    "news_7": "yangiliklar soni (7 kun)", "news_imp_30": "eng muhim yangilik (30 kun)",
    "news_tone_30": "yangiliklar ta'siri o'rtachasi (30 kun)",
}
IMPACT_SCORE = {"ijobiy": 1.0, "salbiy": -1.0, "neytral": 0.0}

FACT_CUTOFF_HOUR = 17  # savdo 17:00 da tugaydi — undan keyingi fakt ertangi kun feature'i


@dataclass
class RawData:
    bars: pd.DataFrame  # isin, date, close, value, traded
    org_of: dict[str, int]
    facts: pd.DataFrame  # organization_id, pub_date (Toshkent mahalliy)
    dividends: pd.DataFrame  # organization_id, pub_date, common_amount
    usd: pd.Series  # date -> kurs
    # isin, published (Toshkent mahalliy), importance, tone (+1/0/-1). Rasmiy faktlar bu yerda emas
    news: pd.DataFrame = field(default_factory=lambda: pd.DataFrame(
        columns=["isin", "published", "importance", "tone"]))


def load_raw(session: Session, market: str = "STK") -> RawData:
    secs = session.execute(select(Security.isin, Security.organization_id)
                           .where(Security.market_id == market)).all()
    org_of = {i: o for i, o in secs if o is not None}
    q = select(DailyBar.isin, DailyBar.date, DailyBar.close, DailyBar.value, DailyBar.traded) \
        .where(DailyBar.isin.in_([i for i, _ in secs]))
    bars = pd.DataFrame(session.execute(q).all(), columns=["isin", "date", "close", "value", "traded"])
    facts = pd.DataFrame(session.execute(select(Fact.organization_id, Fact.pub_date)).all(),
                         columns=["organization_id", "pub_date"])
    divs = pd.DataFrame(session.execute(select(Dividend.organization_id, Dividend.pub_date,
                                               Dividend.common_amount)).all(),
                        columns=["organization_id", "pub_date", "common_amount"])
    fx = session.execute(select(FxRate.date, FxRate.rate, FxRate.nominal)
                         .where(FxRate.currency == "USD").order_by(FxRate.date)).all()
    usd = pd.Series({pd.Timestamp(d): float(r) / (n or 1) for d, r, n in fx}, dtype=float)
    return RawData(bars, org_of, facts, divs, usd, load_news(session))


def load_news(session: Session) -> pd.DataFrame:
    """Kompaniyaga bog'langan, bozorga oid yangiliklar (rasmiy faktlar `facts_30` da, takrorlanmaydi)."""
    rows = session.execute(
        select(NewsEntity.isin, func.coalesce(NewsItem.published_at, NewsItem.collected_at),
               NewsAnalysis.importance, NewsAnalysis.impact)
        .join(NewsItem, NewsItem.id == NewsEntity.news_id)
        .join(NewsAnalysis, NewsAnalysis.news_id == NewsItem.id)
        .join(NewsSource, NewsSource.id == NewsItem.source_id)
        .where(NewsAnalysis.relevant.is_(True), NewsSource.kind != "openinfo_facts")).all()
    df = pd.DataFrame(rows, columns=["isin", "published", "importance", "impact"])
    # bazada UTC -> Toshkent mahalliy (savdo 17:00 chegarasi mahalliy vaqtda)
    df["published"] = pd.to_datetime(df["published"]) + timedelta(hours=5)
    df["importance"] = pd.to_numeric(df["importance"], errors="coerce").astype(float)
    df["tone"] = df["impact"].map(IMPACT_SCORE).fillna(0.0).astype(float)
    return df[["isin", "published", "importance", "tone"]].drop_duplicates()


def _wide(bars: pd.DataFrame) -> tuple[pd.DatetimeIndex, pd.DataFrame, pd.DataFrame]:
    b = bars.copy()
    b["date"] = pd.to_datetime(b["date"])
    b["close"] = pd.to_numeric(b["close"], errors="coerce").astype(float)
    b["value"] = pd.to_numeric(b["value"], errors="coerce").astype(float).fillna(0.0)
    t = b[b["traded"].astype(bool) & b["close"].gt(0)]
    sessions = pd.DatetimeIndex(sorted(t["date"].unique()))
    close = t.pivot_table(index="date", columns="isin", values="close", aggfunc="last") \
        .reindex(sessions)
    value = t.pivot_table(index="date", columns="isin", values="value", aggfunc="sum") \
        .reindex(sessions).reindex(columns=close.columns).fillna(0.0)
    return sessions, close, value


def _rsi(p: pd.DataFrame, period: int = 14) -> pd.DataFrame:
    d = p.diff()
    gain = d.clip(lower=0).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    loss = (-d.clip(upper=0)).ewm(alpha=1 / period, adjust=False, min_periods=period).mean()
    rs = gain / loss.replace(0, np.nan)
    out = 100 - 100 / (1 + rs)
    return out.where(loss > 0, np.where(gain > 0, 100.0, 50.0)).where(gain.notna())


def _event_counts(sessions: pd.DatetimeIndex, cols, events: pd.DataFrame, org_of: dict,
                  window_days: int, cutoff_hour: int) -> pd.DataFrame:
    """Har sessiya t uchun: (t - window, t kuni cutoff_hour] oralig'idagi hodisalar soni."""
    out = pd.DataFrame(0.0, index=sessions, columns=cols)
    if events.empty:
        return out
    ev = events.dropna(subset=["pub_date"]).copy()
    ev["pub_date"] = pd.to_datetime(ev["pub_date"])
    by_org = {o: np.sort(g["pub_date"].values) for o, g in ev.groupby("organization_id")}
    ends = (sessions + pd.Timedelta(hours=cutoff_hour)).values
    starts = (sessions - pd.Timedelta(days=window_days) + pd.Timedelta(hours=cutoff_hour)).values
    for isin in cols:
        times = by_org.get(org_of.get(isin))
        if times is None or not len(times):
            continue
        out[isin] = (np.searchsorted(times, ends, side="right")
                     - np.searchsorted(times, starts, side="right")).astype(float)
    return out


def _news_features(sessions: pd.DatetimeIndex, cols, news: pd.DataFrame,
                   cutoff_hour: int) -> dict[str, pd.DataFrame]:
    """news_7: soni (7 kun); news_imp_30: eng yuqori muhimlik; news_tone_30: o'rtacha ta'sir.
    Faqat t kuni cutoff_hour gacha chiqqanlar (look-ahead yo'q). Yangilik bo'lmasa 0."""
    out = {k: pd.DataFrame(0.0, index=sessions, columns=cols)
           for k in ("news_7", "news_imp_30", "news_tone_30")}
    if news.empty:
        return out
    ends = (sessions + pd.Timedelta(hours=cutoff_hour)).values
    s7 = (sessions - pd.Timedelta(days=7) + pd.Timedelta(hours=cutoff_hour)).values
    s30 = (sessions - pd.Timedelta(days=30) + pd.Timedelta(hours=cutoff_hour)).values
    for isin, g in news.groupby("isin"):
        if isin not in out["news_7"].columns:
            continue
        g = g.sort_values("published")
        t = g["published"].values
        imp, tone = g["importance"].to_numpy(float), g["tone"].to_numpy(float)
        hi = np.searchsorted(t, ends, side="right")
        lo7 = np.searchsorted(t, s7, side="right")
        lo30 = np.searchsorted(t, s30, side="right")
        out["news_7"][isin] = (hi - lo7).astype(float)
        win = list(zip(lo30, hi, strict=True))
        out["news_imp_30"][isin] = [imp[a:b].max() if b > a else 0.0 for a, b in win]
        out["news_tone_30"][isin] = [tone[a:b].mean() if b > a else 0.0 for a, b in win]
    return out


def _last_dividend_yield(sessions, cols, divs: pd.DataFrame, org_of: dict, price: pd.DataFrame):
    """Oxirgi 365 kunda e'lon qilingan (t gacha) oddiy aksiya dividendi / narx."""
    out = pd.DataFrame(0.0, index=sessions, columns=cols)
    d = divs.dropna(subset=["pub_date", "common_amount"]).copy()
    if d.empty:
        return out
    d["pub_date"] = pd.to_datetime(d["pub_date"])
    d["amt"] = pd.to_numeric(d["common_amount"], errors="coerce").astype(float)
    for isin in cols:
        g = d[d["organization_id"] == org_of.get(isin)].sort_values("pub_date")
        if g.empty:
            continue
        s = pd.Series(g["amt"].values, index=g["pub_date"].values)
        s = s[~s.index.duplicated(keep="last")]
        cutoff = sessions + pd.Timedelta(hours=FACT_CUTOFF_HOUR)
        idx = np.searchsorted(s.index.values, cutoff.values, side="right") - 1
        amt = np.where(idx >= 0, s.values[np.clip(idx, 0, None)], np.nan)
        when = np.where(idx >= 0, s.index.values[np.clip(idx, 0, None)], np.datetime64("NaT"))
        fresh = (cutoff.values - when) <= np.timedelta64(365, "D")
        out[isin] = np.where(fresh, amt, 0.0) / price[isin].values
    return out


def build_panel(raw: RawData, horizons: list[int], lag: int = 1,
                min_traded_share: float = 0.6) -> tuple[pd.DataFrame, dict]:
    """Uzun format panel + meta (sessiyalar, qamrov sanalari)."""
    if raw.bars.empty:
        return pd.DataFrame(), {"sessions": 0}
    sessions, close, value = _wide(raw.bars)
    cols = close.columns
    traded = close.notna()
    p = close.ffill()
    lp = np.log(p)
    lr = lp.diff()
    f: dict[str, pd.DataFrame] = {}
    for k in (1, 5, 20, 60):
        f[f"r{k}"] = lp - lp.shift(k)
    f["vol20"] = lr.rolling(20, min_periods=15).std()
    f["ts20"] = traded.rolling(20, min_periods=20).mean()
    f["ts250"] = traded.rolling(250, min_periods=120).mean()
    f["vlr"] = np.log1p(value.rolling(5).mean()) - np.log1p(value.rolling(60, min_periods=20).mean())
    f["rsi14"] = _rsi(p)
    f["d_sma20"] = p / p.rolling(20, min_periods=15).mean() - 1
    f["d_sma50"] = p / p.rolling(50, min_periods=40).mean() - 1
    eligible = traded & f["ts250"].ge(min_traded_share) & p.gt(0)
    for k in (5, 20):
        mk = f[f"r{k}"].where(eligible).median(axis=1)
        f[f"mkt_r{k}"] = pd.DataFrame({c: mk for c in cols}, index=sessions)
    f["rel_r20"] = f["r20"] - f["mkt_r20"]
    f["dow"] = pd.DataFrame({c: sessions.day_of_week for c in cols}, index=sessions).astype(float)
    f["month"] = pd.DataFrame({c: sessions.month for c in cols}, index=sessions).astype(float)
    if len(raw.usd) >= 2:
        usd = raw.usd.sort_index()
        on = usd.reindex(usd.index.union(sessions)).ffill().reindex(sessions)
        back = usd.reindex(usd.index.union(sessions - pd.Timedelta(days=28))).ffill() \
            .reindex(sessions - pd.Timedelta(days=28)).values
        fx = np.log(on.values / back)
        fx[sessions < usd.index.min() + pd.Timedelta(days=28)] = np.nan
        f["fx_r20"] = pd.DataFrame({c: fx for c in cols}, index=sessions)
    else:
        f["fx_r20"] = pd.DataFrame(np.nan, index=sessions, columns=cols)
    # faktlar/dividendlar: qamrov boshlanishidan oldin NaN ("noma'lum", 0 emas)
    fact_start = pd.to_datetime(raw.facts["pub_date"]).min() if not raw.facts.empty else None
    div_start = pd.to_datetime(raw.dividends["pub_date"]).min() if not raw.dividends.empty else None
    f["facts_30"] = _event_counts(sessions, cols, raw.facts, raw.org_of, 30, FACT_CUTOFF_HOUR)
    f["div_90"] = _event_counts(sessions, cols, raw.dividends, raw.org_of, 90, FACT_CUTOFF_HOUR) \
        .clip(upper=1)
    f["dy_ann"] = _last_dividend_yield(sessions, cols, raw.dividends, raw.org_of, p)
    news_start = raw.news["published"].min() if not raw.news.empty else None
    f.update(_news_features(sessions, cols, raw.news, FACT_CUTOFF_HOUR))
    for key, start in (("facts_30", fact_start), ("div_90", div_start), ("dy_ann", div_start),
                       ("news_7", news_start), ("news_imp_30", news_start), ("news_tone_30", news_start)):
        if start is None or pd.isna(start):
            f[key][:] = np.nan
        else:
            f[key] = f[key].where(pd.Series(sessions >= start + pd.Timedelta(days=30),
                                            index=sessions), axis=0)
    # maqsadlar
    entry_ok = traded.shift(-lag, fill_value=False)
    entry = p.shift(-lag)
    tg: dict[str, pd.DataFrame] = {}
    for h in horizons:
        fwd = np.log(p.shift(-(lag + h)) / entry)
        tg[f"fwd_{h}"] = fwd.where(entry_ok)
    tg["fut_vol20"] = lr.rolling(20, min_periods=15).std().shift(-20)

    frames = {k: v.where(eligible) for k, v in {**f, **tg}.items()}
    stacked = {k: v.stack(future_stack=True) for k, v in frames.items()}
    panel = pd.DataFrame(stacked)
    panel = panel[eligible.stack(future_stack=True).reindex(panel.index).fillna(False).astype(bool)]
    panel.index.names = ["date", "isin"]
    panel = panel.reset_index()
    sidx = pd.Series(np.arange(len(sessions)), index=sessions)
    panel["sidx"] = sidx.reindex(panel["date"]).values
    for h in horizons:
        panel[f"y_{h}"] = np.where(panel[f"fwd_{h}"].isna(), np.nan,
                                   (panel[f"fwd_{h}"] > 0).astype(float))
    meta = {
        "sessions": len(sessions),
        "first_session": sessions[0].date().isoformat(),
        "last_session": sessions[-1].date().isoformat(),
        "fact_coverage_from": fact_start.date().isoformat() if fact_start is not None
        and not pd.isna(fact_start) else None,
        "dividend_coverage_from": div_start.date().isoformat() if div_start is not None
        and not pd.isna(div_start) else None,
        "fx_coverage_from": raw.usd.index.min().date().isoformat() if len(raw.usd) else None,
        "news_coverage_from": news_start.date().isoformat() if news_start is not None
        and not pd.isna(news_start) else None,
        "eligible_rows": int(len(panel)),
        "eligible_stocks": int(panel["isin"].nunique()) if len(panel) else 0,
    }
    return panel, meta

