"""Telegram bot: buyruqlar (faqat ruxsat etilgan chat_id'lar uchun).

Buyruqlar sof funksiya `handle()` orqali ishlaydi — testlash va `uzma bot --simulate` uchun.
"""

from __future__ import annotations

import logging
import threading
import time

from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from uzma.alerts import messages as msg
from uzma.alerts.service import now_tashkent, summary_alerts
from uzma.alerts.telegram import TelegramClient, TelegramError
from uzma.config import Settings
from uzma.database import utcnow
from uzma.models.db import AlertRule, WatchItem
from uzma.service import market_state, resolve_security

log = logging.getLogger(__name__)
MAX_WATCH = 50
MAX_RULES = 50

HELP = """<b>UZ Market Analyzer bot</b>
Ma'lumot: openinfo.uz (Toshkent fond birjasi). Bu bot investitsiya maslahati bermaydi —
faqat siz belgilagan shartlar bo'yicha xabar yuboradi.

<b>Kuzatuv ro'yxati</b> (yangi muhim fakt va dividend e'lonlari avtomatik keladi):
/watch HMKB UZTL — qo'shish
/unwatch HMKB — olib tashlash
/list — ro'yxat va bugungi narxlar

<b>Ogohlantirishlar</b>:
/above HMKB 120 — narx 120 so'mdan yuqoriga chiqsa
/below HMKB 100 — narx 100 so'mdan pastga tushsa
/move HMKB 5 — kunlik o'zgarish ±5% dan oshsa (ticker'siz: butun kuzatuv ro'yxatiga)
/volume HMKB 3 — savdo hajmi odatdagidan 3 barobar ko'p bo'lsa (ticker'siz: butun ro'yxatga)
/rules — qoidalar, /del 3 — qoidani o'chirish

<b>Ma'lumot</b>:
/stock HMKB — qisqa ko'rsatkichlar
/summary — bugungi qisqa hisobot"""


def _state(sf, settings):
    st = market_state(sf, settings)
    if st is None:
        raise BotError("Bazada savdo ma'lumoti yo'q.")
    return st


class BotError(Exception):
    pass


def _security(sf, settings, key: str):
    st = _state(sf, settings)
    sec = resolve_security(st["secs"], key)
    if sec is None:
        raise BotError(f"«{msg.escape(key)}» topilmadi. Ticker (masalan HMKB) yoki ISIN yozing.")
    return sec, st


def _number(v: str) -> float:
    try:
        x = float(v.replace(",", ".").replace("%", "").replace("x", ""))
    except ValueError:
        raise BotError(f"«{msg.escape(v)}» son emas.") from None
    if x <= 0:
        raise BotError("Son musbat bo'lishi kerak.")
    return x


def cmd_watch(sf, settings, chat_id, args):
    if not args:
        raise BotError("Misol: /watch HMKB UZTL")
    added = []
    for key in args:
        sec, _ = _security(sf, settings, key)
        with sf() as s:
            mine = s.query(WatchItem).filter_by(chat_id=chat_id)
            if mine.filter_by(isin=sec["isin"]).count():  # ro'yxat to'la bo'lsa ham limit xatosi emas
                added.append(f"{sec['ticker']} (avval qo'shilgan)")
                continue
            if mine.count() >= MAX_WATCH:
                raise BotError(f"Ko'pi bilan {MAX_WATCH} ta qog'oz kuzatish mumkin.")
        try:
            with sf.begin() as s:
                s.add(WatchItem(chat_id=chat_id, isin=sec["isin"], created_at=utcnow()))
            added.append(sec["ticker"] or sec["isin"])
        except IntegrityError:
            added.append(f"{sec['ticker']} (avval qo'shilgan)")
    return ("✅ Kuzatuvga qo'shildi: " + ", ".join(added) +
            "\nEndi bu kompaniyalarning yangi muhim faktlari va dividend e'lonlari keladi.")


def cmd_unwatch(sf, settings, chat_id, args):
    if not args:
        raise BotError("Misol: /unwatch HMKB")
    sec, _ = _security(sf, settings, args[0])
    with sf.begin() as s:
        n = s.execute(delete(WatchItem).where(WatchItem.chat_id == chat_id,
                                              WatchItem.isin == sec["isin"])).rowcount
    return f"Olib tashlandi: {sec['ticker']}" if n else f"{sec['ticker']} kuzatuvda emas edi."


def cmd_list(sf, settings, chat_id, args):
    st = _state(sf, settings)
    with sf() as s:
        isins = [w.isin for w in s.execute(select(WatchItem).where(WatchItem.chat_id == chat_id))
                 .scalars()]
    if not isins:
        return "Kuzatuv ro'yxati bo'sh. Qo'shish: /watch HMKB"
    m = st["metrics"]
    lines = ["<b>Kuzatuv ro'yxati</b>"]
    for r in m[m["isin"].isin(isins)].sort_values("ticker").to_dict(orient="records"):
        lines.append(f"• {msg.name(r)}: {msg.num(r['last_close'])} so'm ({msg.pct(r['chg_1d'])}), "
                     f"oxirgi savdo {r['last_trade_date']}")
    return "\n".join(lines) + msg.footer(st["as_of"])


def _fmt(v) -> str:
    return f"{float(v):,.6f}".rstrip("0").rstrip(".").replace(",", " ")


def describe(kind: str, value) -> str:
    v = _fmt(value)
    return {
        "price_above": f"narx {v} so'mdan yuqoriga chiqsa",
        "price_below": f"narx {v} so'mdan pastga tushsa",
        "day_move": f"kunlik o'zgarish ±{v}% dan oshsa",
        "volume_spike": f"savdo hajmi odatdagidan {v} barobar ko'p bo'lsa",
    }[kind]


def _add_rule(sf, settings, chat_id, kind, args, ticker_optional=False):
    if ticker_optional and len(args) == 1:
        isin, label, value = None, "butun kuzatuv ro'yxati", _number(args[0])
    elif len(args) == 2:
        sec, _ = _security(sf, settings, args[0])
        isin, label, value = sec["isin"], sec["ticker"], _number(args[1])
    else:
        raise BotError(HELP)
    with sf.begin() as s:
        if s.query(AlertRule).filter_by(chat_id=chat_id, active=True).count() >= MAX_RULES:
            raise BotError(f"Ko'pi bilan {MAX_RULES} ta qoida.")
        r = AlertRule(chat_id=chat_id, kind=kind, isin=isin, threshold=value, active=True,
                      created_at=utcnow())
        s.add(r)
        s.flush()
        rid = r.id
    return f"✅ Qoida #{rid}: {label} — {describe(kind, value)}, xabar yuboriladi."


def cmd_rules(sf, settings, chat_id, args):
    st = market_state(sf, settings)
    tick = dict(zip(st["secs"]["isin"], st["secs"]["ticker"], strict=False)) if st else {}
    with sf() as s:
        rules = s.execute(select(AlertRule).where(AlertRule.chat_id == chat_id,
                                                  AlertRule.active.is_(True))
                          .order_by(AlertRule.id)).scalars().all()
    if not rules:
        return "Qoidalar yo'q. Misol: /above HMKB 120"
    lines = ["<b>Qoidalaringiz</b>"]
    for r in rules:
        who = tick.get(r.isin, r.isin) if r.isin else "kuzatuv ro'yxati"
        lines.append(f"#{r.id} {who}: {describe(r.kind, r.threshold)}")
    return "\n".join(lines) + "\nO'chirish: /del ID"


def cmd_del(sf, settings, chat_id, args):
    if not args or not args[0].lstrip("#").isdigit():
        raise BotError("Misol: /del 3")
    rid = int(args[0].lstrip("#"))
    with sf.begin() as s:
        r = s.get(AlertRule, rid)
        if r is None or r.chat_id != chat_id or not r.active:
            raise BotError(f"#{rid} qoida topilmadi.")
        r.active = False
    return f"#{rid} qoida o'chirildi."


def cmd_stock(sf, settings, chat_id, args):
    if not args:
        raise BotError("Misol: /stock HMKB")
    sec, st = _security(sf, settings, args[0])
    m = st["metrics"]
    rows = m[m["isin"] == sec["isin"]].to_dict(orient="records")
    if not rows:
        raise BotError("Bu qog'oz bo'yicha savdo ma'lumoti yo'q.")
    r = rows[0]
    lines = [
        msg.name(r),
        f"Narx: <b>{msg.num(r['last_close'])} so'm</b> ({msg.pct(r['chg_1d'])} kunlik), "
        f"oxirgi savdo {r['last_trade_date']}",
        f"1 hafta: {msg.pct(r.get('chg_1w'))} · 1 oy: {msg.pct(r.get('chg_1m'))} · "
        f"1 yil: {msg.pct(r.get('chg_1y'))}",
        f"Kunlik savdo (30 sessiya o'rtachasi): {msg.som(r['avg_daily_value_30'])} so'm, "
        f"savdo kunlari {msg.pct(r['traded_share_30'], 0, False)}",
        f"P/E: {msg.num(r.get('pe'), 1)} · P/B: {msg.num(r.get('pb'), 2)} · "
        f"ROE: {msg.pct(r.get('roe'), 1, False)}",
        f"Dividend daromadliligi: {msg.pct(r.get('dividend_yield'), 1, False)} "
        f"(MB stavkasi {msg.pct(settings.cbu_policy_rate, 1, False)})",
    ]
    if r.get("fund_flags"):
        lines.append(f"⚠ {msg.escape(r['fund_flags'])}")
    return "\n".join(lines) + msg.footer(st["as_of"])


def cmd_summary(sf, settings, chat_id, args):
    alerts = summary_alerts(sf, settings, now_tashkent(), [chat_id], force=True)
    if not alerts:
        raise BotError("Bazada savdo ma'lumoti yo'q.")
    return alerts[0].text


COMMANDS = {
    "start": lambda *a: HELP, "help": lambda *a: HELP,
    "watch": cmd_watch, "unwatch": cmd_unwatch, "list": cmd_list,
    "above": lambda sf, st, c, a: _add_rule(sf, st, c, "price_above", a),
    "below": lambda sf, st, c, a: _add_rule(sf, st, c, "price_below", a),
    "move": lambda sf, st, c, a: _add_rule(sf, st, c, "day_move", a, ticker_optional=True),
    "volume": lambda sf, st, c, a: _add_rule(sf, st, c, "volume_spike", a, ticker_optional=True),
    "rules": cmd_rules, "del": cmd_del, "stock": cmd_stock, "summary": cmd_summary,
}


def handle(sf, settings: Settings, chat_id: int, text: str) -> str | None:
    text = (text or "").strip()
    if not text.startswith("/"):
        return "Buyruqlar ro'yxati: /help"
    head, *args = text.split()
    cmd = head[1:].split("@", 1)[0].lower()
    fn = COMMANDS.get(cmd)
    if fn is None:
        return "Noma'lum buyruq. Ro'yxat: /help"
    try:
        return fn(sf, settings, chat_id, args)
    except BotError as e:
        return str(e)
    except Exception:  # noqa: BLE001
        log.exception("Bot buyrug'i xato: %s", cmd)
        return "Ichki xato yuz berdi. Keyinroq urinib ko'ring."


def run_bot(sf, tg: TelegramClient, settings: Settings, stop: threading.Event | None = None) -> None:
    stop = stop or threading.Event()
    allowed = settings.allowed_chat_ids
    if not allowed:
        log.warning("UZMA_TELEGRAM_ALLOWED_CHAT_IDS bo'sh: bot hech kimga javob bermaydi. "
                    "Botga /start yozing va quyidagi logdan chat_id ni oling.")
    offset = None
    log.info("Bot ishga tushdi (ruxsat etilgan chatlar: %d ta)", len(allowed))
    while not stop.is_set():
        try:
            updates = tg.get_updates(offset, timeout=30)
        except TelegramError as e:
            log.warning("getUpdates: %s", e)
            stop.wait(5)
            continue
        for u in updates:
            offset = u["update_id"] + 1
            m = u.get("message") or {}
            chat_id = (m.get("chat") or {}).get("id")
            text = m.get("text")
            if chat_id is None or not text:
                continue
            if chat_id not in allowed:
                log.warning("Ruxsatsiz chat: chat_id=%s (ruxsat berish uchun .env dagi "
                            "UZMA_TELEGRAM_ALLOWED_CHAT_IDS ga qo'shing)", chat_id)
                continue  # javob berilmaydi
            reply = handle(sf, settings, chat_id, text)
            if reply:
                try:
                    tg.send_message(chat_id, reply)
                except TelegramError as e:
                    log.warning("Javob yuborilmadi: %s", e)
        time.sleep(0.2)
