"""Ogohlantirish qoidalarini baholash (sof funksiyalar: bazaga yozmaydi, Telegram'ga yubormaydi).

Qoidalar:
* price_above / price_below — narx darajani KESIB O'TGANDA (oldingi savdo kuni yopilishi
  darajaning narigi tomonida edi). Har kuni takror xabar bo'lmasligi uchun.
* day_move — |oldingi savdo kuniga nisbatan o'zgarish| ≥ N%.
* volume_spike — bugungi savdo hajmi oldingi 30 sessiya o'rtachasidan N barobar ko'p.
* Kuzatuvdagi kompaniyada yangi muhim fakt / dividend e'loni — qoidasiz, avtomatik.

Narx qoidalari faqat qog'oz shu sessiyada (`as_of`) savdo qilingan bo'lsa ishlaydi va qoida
yaratilgan kundan oldingi ma'lumotga ishlamaydi.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta

import pandas as pd

from uzma.alerts import messages as msg
from uzma.config import TASHKENT

KINDS = {
    "price_above": "Narx darajadan yuqoriga chiqsa",
    "price_below": "Narx darajadan pastga tushsa",
    "day_move": "Kunlik o'zgarish ≥ N%",
    "volume_spike": "Hajm odatdagidan N barobar ko'p",
}
VOLUME_LOOKBACK = 30
VOLUME_MIN_SESSIONS = 10
FACT_MAX_AGE = timedelta(days=7)


@dataclass
class Alert:
    chat_id: int
    kind: str
    key: str
    text: str
    rule_id: int | None = None


def utc_to_tashkent_naive(dt: datetime) -> datetime:
    from datetime import UTC
    return dt.replace(tzinfo=UTC).astimezone(TASHKENT).replace(tzinfo=None)


def bar_context(bars: pd.DataFrame, as_of: date) -> dict[str, dict]:
    """Har bir qog'oz uchun: oldingi savdo kuni yopilishi, bugungi hajm, 30 sessiya o'rtachasi."""
    out: dict[str, dict] = {}
    if bars.empty:
        return out
    b = bars.copy()
    b["d"] = pd.to_datetime(b["date"]).dt.date
    b = b[b["d"] <= as_of].sort_values("d")
    for isin, g in b.groupby("isin"):
        today = g[g["d"] == as_of]
        traded_before = g[(g["d"] < as_of) & g["traded"] & g["close"].notna()]
        hist = g[g["d"] < as_of].tail(VOLUME_LOOKBACK)
        out[isin] = {
            "traded_today": bool(len(today) and today["traded"].iloc[0]),
            "prev_close": float(traded_before["close"].iloc[-1]) if len(traded_before) else None,
            "value_today": float(today["value"].fillna(0).iloc[0]) if len(today) else 0.0,
            "avg_value": float(hist["value"].fillna(0).astype(float).mean()) if len(hist) else 0.0,
            "sessions": len(hist),
        }
    return out


def evaluate_rules(rules, metrics: pd.DataFrame, bars: pd.DataFrame, as_of: date,
                   watch: dict[int, set[str]]) -> list[Alert]:
    rows = {r["isin"]: r for r in metrics.to_dict(orient="records")}
    ctx = bar_context(bars, as_of)
    alerts: list[Alert] = []
    for rule in rules:
        if not rule.active:
            continue
        created = utc_to_tashkent_naive(rule.created_at).date() if rule.created_at else as_of
        if as_of < created:
            continue  # qoida yaratilishidan oldingi sessiya
        targets = [rule.isin] if rule.isin else sorted(watch.get(rule.chat_id, set()))
        level = float(rule.threshold)
        for isin in targets:
            row, c = rows.get(isin), ctx.get(isin)
            if row is None or c is None or not c["traded_today"]:
                continue
            key = f"r{rule.id}:{isin}:{as_of.isoformat()}"
            close = float(row["last_close"])
            text = None
            if rule.kind in ("price_above", "price_below"):
                prev = c["prev_close"]
                if prev is None:
                    continue
                if rule.kind == "price_above" and prev < level <= close:
                    text = msg.price_cross(row, level, True, prev)
                elif rule.kind == "price_below" and prev > level >= close:
                    text = msg.price_cross(row, level, False, prev)
            elif rule.kind == "day_move":
                chg = row.get("chg_1d")
                if chg is not None and chg == chg and abs(chg) * 100 >= level:
                    text = msg.day_move(row, level)
            elif rule.kind == "volume_spike":
                avg = c["avg_value"]
                if c["sessions"] >= VOLUME_MIN_SESSIONS and avg > 0 and c["value_today"] >= level * avg:
                    text = msg.volume_spike(row, c["value_today"] / avg, c["value_today"], avg)
            if text:
                alerts.append(Alert(rule.chat_id, rule.kind, key, text + msg.footer(as_of), rule.id))
    return alerts


def evaluate_disclosures(watch_items, secs: pd.DataFrame, facts, dividends,
                         now_tashkent: datetime) -> list[Alert]:
    """Kuzatuvdagi qog'ozlar kompaniyalari bo'yicha yangi faktlar/dividendlar.
    Faqat kuzatuvga qo'shilgandan keyin e'lon qilinganlari va oxirgi 7 kun ichidagilari."""
    org_of = dict(zip(secs["isin"], secs["organization_id"], strict=False))
    tickers_of: dict[int, list[str]] = defaultdict(list)
    for isin, t, o in secs[["isin", "ticker", "organization_id"]].itertuples(index=False):
        if o is not None and o == o:
            tickers_of[int(o)].append(t or isin)
    # chat -> org -> eng erta kuzatuv vaqti
    watched: dict[int, dict[int, datetime]] = defaultdict(dict)
    for w in watch_items:
        o = org_of.get(w.isin)
        if o is None or o != o:
            continue
        since = utc_to_tashkent_naive(w.created_at)
        prev = watched[w.chat_id].get(int(o))
        watched[w.chat_id][int(o)] = min(prev, since) if prev else since
    oldest = now_tashkent - FACT_MAX_AGE
    alerts: list[Alert] = []
    for chat_id, orgs in watched.items():
        for f in facts:
            since = orgs.get(f.organization_id)
            if since and f.pub_date and f.pub_date >= max(since, oldest):
                t = ", ".join(sorted(tickers_of[f.organization_id]))
                alerts.append(Alert(chat_id, "fact", f"fact:{f.id}", msg.new_fact(t, f)))
        for d in dividends:
            since = orgs.get(d.organization_id)
            if since and d.pub_date and d.pub_date >= max(since, oldest):
                t = ", ".join(sorted(tickers_of[d.organization_id]))
                alerts.append(Alert(chat_id, "dividend", f"div:{d.id}", msg.new_dividend(t, d)))
    return alerts
