"""Xabar matnlari (o'zbekcha, neytral: "sotib oling/soting" yo'q)."""

from __future__ import annotations

import math
import re
from datetime import date
from html import escape

DISCLAIMER_SHORT = "Bu investitsiya maslahati emas."


def _bad(v) -> bool:
    return v is None or (isinstance(v, float) and math.isnan(v))


def num(v, digits: int | None = None) -> str:
    if _bad(v):
        return "—"
    v = float(v)
    if digits is None:
        digits = 2 if abs(v) < 100 else 0
    return f"{v:,.{digits}f}".replace(",", " ")


def pct(v, digits: int = 1, signed: bool = True) -> str:
    if _bad(v):
        return "—"
    s = f"{float(v) * 100:.{digits}f}"
    if float(s) == 0:
        return f"{0:.{digits}f}%"
    return f"{'+' if signed and v > 0 else ''}{s}%"


def som(v) -> str:
    if _bad(v):
        return "—"
    v = float(v)
    for div, unit in ((1e12, "trln"), (1e9, "mlrd"), (1e6, "mln")):
        if abs(v) >= div:
            return f"{v / div:.1f} {unit}".replace(".", ",")
    return num(v, 0)


def name(row) -> str:
    t = row.get("ticker") or row.get("isin")
    n = re.sub(r"[<>\"]", "", row.get("short_name") or "").strip()
    return f"<b>{escape(str(t))}</b>" + (f" — {escape(n)}" if n else "")


def footer(as_of: date | None) -> str:
    d = as_of.isoformat() if as_of else "—"
    return f"\n<i>Manba: openinfo.uz · ma'lumot sanasi {d}. {DISCLAIMER_SHORT}</i>"


def price_cross(row, level: float, above: bool, prev_close: float) -> str:
    word = "dan yuqoriga chiqdi" if above else "dan pastga tushdi"
    return (f"🔔 {name(row)}\nNarx siz belgilagan {num(level)} so'm darajasi{word}: "
            f"{num(prev_close)} → <b>{num(row['last_close'])}</b> so'm.")


def day_move(row, threshold: float) -> str:
    arrow = "📈" if row["chg_1d"] > 0 else "📉"
    return (f"{arrow} {name(row)}\nBugungi o'zgarish <b>{pct(row['chg_1d'])}</b> "
            f"(chegara ±{num(threshold, 1)}%). Narx: {num(row['last_close'])} so'm. "
            f"Oldingi savdo kuniga nisbatan.")


def volume_spike(row, ratio: float, value: float, avg: float) -> str:
    return (f"📊 {name(row)}\nBugungi savdo hajmi odatdagidan <b>{ratio:.1f} barobar</b> ko'p: "
            f"{som(value)} so'm (oxirgi 30 sessiya o'rtachasi {som(avg)} so'm). "
            f"Narx: {num(row['last_close'])} so'm ({pct(row.get('chg_1d'))}). "
            f"Katta hajm ko'pincha yangilik yoki yirik bitim bilan bog'liq — sababini tekshiring.")


def new_fact(tickers: str, fact) -> str:
    link = f'\n<a href="{escape(fact.link)}">Asl matn (openinfo.uz)</a>' if fact.link else ""
    when = fact.pub_date.strftime("%Y-%m-%d %H:%M") if fact.pub_date else ""
    return (f"📰 <b>{escape(tickers)}</b>: yangi muhim fakt ({when})\n"
            f"{escape(fact.title or fact.short_title or '')}{link}")


def new_dividend(tickers: str, d) -> str:
    lines = [f"💰 <b>{escape(tickers)}</b>: dividend e'loni"]
    if d.common_amount:
        lines.append(f"Oddiy aksiyaga: <b>{num(d.common_amount)}</b> so'm"
                     + (f" (to'lov {d.common_start} – {d.common_end})" if d.common_start else ""))
    if d.pref_amount:
        lines.append(f"Imtiyozli aksiyaga: <b>{num(d.pref_amount)}</b> so'm"
                     + (f" (to'lov {d.pref_start} – {d.pref_end})" if d.pref_start else ""))
    if d.decision_date:
        lines.append(f"Qaror sanasi: {d.decision_date}")
    if d.link:
        lines.append(f'<a href="{escape(d.link)}">Asl e\'lon (openinfo.uz)</a>')
    return "\n".join(lines)
