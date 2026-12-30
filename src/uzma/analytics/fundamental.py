"""Fundamental ko'rsatkichlar: kapitalizatsiya, P/E, P/B, dividend daromadliligi, ROE,
qarz/kapital, foyda o'sishi va dividendni Markaziy bank stavkasi bilan solishtirish.

Qoidalar (halollik uchun):
* P/E va P/B **kompaniya darajasida**: kapitalizatsiya = barcha aksiya turlari (oddiy +
  imtiyozli) bo'yicha `aksiyalar soni x bizning oxirgi narx`. Aksiyalar soni bo'lmasa —
  openinfo market_cap (eslatma bilan).
* Foyda: openinfo TTM (oxirgi 4 chorak) bo'lsa — u, aks holda oxirgi yillik sof foyda.
* Zarar ko'rgan kompaniyada P/E hisoblanmaydi (manfiy P/E ma'nosiz).
* Dividend daromadliligi: oxirgi 365 kunda to'lovi boshlangan (yoki qaror qilingan) dividendlar
  yig'indisi / oxirgi narx. Oddiy aksiyaga — oddiy summa, imtiyozliga — imtiyozli summa.
* Banklarda qarz/kapital tabiiy ravishda yuqori (omonatlar majburiyat hisoblanadi).
"""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

FUND_COLUMNS = [
    "isin", "organization_id", "org_kind", "shares_outstanding", "shares_source", "market_cap",
    "market_cap_source", "earnings", "earnings_basis", "pe", "pb", "equity", "roe",
    "debt_to_equity", "revenue", "net_profit", "earnings_growth_yoy", "report_period",
    "div_ttm", "dividend_yield", "last_div_amount", "last_div_date", "div_vs_policy",
    "div_real", "fund_flags",
]
COMMON = "01"
STALE_REPORT_DAYS = 548  # ~1,5 yil: oxirgi yillik hisobot bundan eski bo'lsa ogohlantiramiz


def quality_flags(row: dict, as_of: date) -> list[str]:
    """Ko'rsatkichlarni yashirmaymiz, lekin g'ayrioddiy qiymatlarni belgilaymiz."""
    flags = []
    rp = row.get("report_period")
    if rp is None:
        flags.append("yillik hisobot yo'q")
    elif (as_of - rp).days > STALE_REPORT_DAYS:
        flags.append(f"hisobot eski ({rp:%Y})")
    if "openinfo market_cap" in (row.get("market_cap_source") or ""):
        flags.append("kapitalizatsiya tekshirilmagan: P/E va P/B ko'rsatilmaydi")
    pb, roe, pe = row.get("pb"), row.get("roe"), row.get("pe")
    if (pb == pb and pb is not None and pb > 30) or (roe == roe and roe is not None and abs(roe) > 1):
        flags.append("g'ayrioddiy qiymat: hisobot birligi yoki kapital xato bo'lishi mumkin")
    if pe == pe and pe is not None and pe > 200:
        flags.append("foyda juda kichik: P/E ma'nosiz darajada katta")
    return flags


def _f(v) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        return math.nan
    return x


def _ratio(a: float, b: float) -> float:
    if pd.isna(a) or pd.isna(b) or b <= 0:
        return math.nan
    return a / b


def dividends_ttm(
    divs: pd.DataFrame, stock_type: str | None, as_of: date
) -> tuple[float, float, date | None]:
    """(365 kunlik yig'indi, oxirgi summa, oxirgi sana) — aksiya turiga mos ustundan."""
    if divs.empty:
        return 0.0, math.nan, None
    pref = stock_type == "02"
    amt, start = ("pref_amount", "pref_start") if pref else ("common_amount", "common_start")
    d = divs.copy()
    d["when"] = d[start].fillna(d["decision_date"])
    d = d[(d[amt].astype(float) > 0) & d["when"].notna()]
    d = d[d["when"] <= as_of]
    if d.empty:
        return 0.0, math.nan, None
    d = d.sort_values("when")
    last = d.iloc[-1]
    window = d[d["when"] > as_of - timedelta(days=365)]
    return float(window[amt].astype(float).sum()), float(last[amt]), last["when"]


def compute_fundamentals(
    securities: pd.DataFrame,  # isin, organization_id, stock_type, shares_outstanding, shares_source
    prices: pd.DataFrame,      # isin, last_close
    financials: pd.DataFrame,  # organization_id, period_end, revenue, net_profit, equity, ...
    kpis: pd.DataFrame,        # isin, organization_id, market_cap, ttm_earnings, ttm_cutoff, total_equity
    dividends: pd.DataFrame,   # organization_id, decision_date, common_*, pref_*
    organizations: pd.DataFrame,  # id, kind
    as_of: date,
    policy_rate: float | None = None,
    inflation: float | None = None,
) -> pd.DataFrame:
    sec = securities.merge(prices, on="isin", how="inner")
    sec = sec[sec["organization_id"].notna()].copy()
    if sec.empty:
        return pd.DataFrame(columns=FUND_COLUMNS)
    sec["organization_id"] = sec["organization_id"].astype(int)
    sec["shares_outstanding"] = sec["shares_outstanding"].map(_f)
    sec["class_cap"] = sec["shares_outstanding"] * sec["last_close"].astype(float)

    kp = kpis.set_index("isin") if not kpis.empty else pd.DataFrame()
    kinds = (dict(zip(organizations["id"], organizations["kind"], strict=False))
             if not organizations.empty else {})

    # kompaniya darajasidagi kapitalizatsiya = jami aksiyalar x ODDIY aksiya narxi
    # (openinfo market_cap bilan bir xil metodika; imtiyozli aksiyalar ham shu narxda hisoblanadi)
    org_cap: dict[int, tuple[float, str]] = {}
    for org_id, g in sec.groupby("organization_id"):
        common = g[(g["stock_type"] == COMMON) & g["shares_outstanding"].notna()]
        if len(common):
            c = common.iloc[0]
            org_cap[org_id] = (float(c["shares_outstanding"]) * float(c["last_close"]),
                               "jami aksiyalar x oddiy aksiya oxirgi narxi")
            continue
        caps = [_f(kp.loc[i, "market_cap"]) for i in g["isin"] if i in kp.index]
        caps = [x for x in caps if not math.isnan(x)]
        # market_cap kompaniya bo'yicha bitta qiymat: qatorlar bo'yicha YIG'ILMAYDI
        org_cap[org_id] = ((caps[0], "openinfo market_cap (oddiy aksiya bizda savdo qilinmagan)")
                           if caps else (math.nan, "yo'q"))

    fin = financials.sort_values("period_end") if not financials.empty else financials
    rows = []
    for r in sec.itertuples():
        org = r.organization_id
        f_org = fin[fin["organization_id"] == org] if not fin.empty else fin
        last = f_org.iloc[-1] if len(f_org) else None
        prev = f_org.iloc[-2] if len(f_org) > 1 else None
        k = kp.loc[r.isin] if r.isin in kp.index else None

        net_profit = _f(last["net_profit"]) if last is not None else math.nan
        ttm = _f(k["ttm_earnings"]) if k is not None else math.nan
        if not math.isnan(ttm):
            earnings, basis = ttm, f"TTM ({k['ttm_cutoff']})"
        elif not math.isnan(net_profit):
            earnings, basis = net_profit, f"yillik {last['period_end']:%Y}"
        else:
            earnings, basis = math.nan, "yo'q"
        equity = _f(k["total_equity"]) if k is not None else math.nan
        if math.isnan(equity) and last is not None:
            equity = _f(last["equity"])
        cap, cap_src = org_cap.get(org, (math.nan, "yo'q"))

        prev_np = _f(last["prev_net_profit"]) if last is not None else math.nan
        if math.isnan(prev_np) and prev is not None:
            prev_np = _f(prev["net_profit"])
        growth = net_profit / prev_np - 1 if prev_np > 0 and not math.isnan(net_profit) else math.nan

        org_divs = dividends[dividends["organization_id"] == org] if not dividends.empty else dividends
        div_sum, last_amt, last_when = dividends_ttm(org_divs, r.stock_type, as_of)
        price = float(r.last_close)
        dy = div_sum / price if price > 0 else math.nan

        rows.append({
            "isin": r.isin, "organization_id": org, "org_kind": kinds.get(org),
            "shares_outstanding": r.shares_outstanding, "shares_source": r.shares_source,
            "market_cap": cap, "market_cap_source": cap_src,
            "earnings": earnings, "earnings_basis": basis,
            "pe": _ratio(cap, earnings), "pb": _ratio(cap, equity), "equity": equity,
            "roe": _ratio(earnings, equity) if earnings == earnings else math.nan,
            "debt_to_equity": (_ratio(_f(last["liabilities"]), _f(last["equity"]))
                               if last is not None else math.nan),
            "revenue": _f(last["revenue"]) if last is not None else math.nan,
            "net_profit": net_profit, "earnings_growth_yoy": growth,
            "report_period": last["period_end"] if last is not None else None,
            "div_ttm": div_sum, "dividend_yield": dy, "last_div_amount": last_amt,
            "last_div_date": last_when,
            "div_vs_policy": dy - policy_rate if policy_rate is not None and dy == dy else math.nan,
            "div_real": dy - inflation if inflation is not None and dy == dy else math.nan,
        })
        rows[-1]["fund_flags"] = "; ".join(quality_flags(rows[-1], as_of))
    out = pd.DataFrame(rows, columns=FUND_COLUMNS)
    # kapitalizatsiyani tekshirib bo'lmasa (oddiy aksiya bizda savdo qilinmagan) — P/E, P/B yo'q:
    # aks holda "pe<8" kabi filtrlar yolg'on natija beradi (masalan AGMKP: P/E 0,3)
    unverified = out["market_cap_source"].str.contains("openinfo market_cap", na=False)
    out.loc[unverified, ["pe", "pb"]] = np.nan
    # manfiy foyda -> P/E ma'nosiz; roe manfiy bo'lishi mumkin (zarar), qoldiramiz
    out.loc[out["earnings"] <= 0, "pe"] = np.nan
    return out
