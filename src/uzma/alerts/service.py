"""Ogohlantirishlarni yig'ish, takrorlarni olib tashlash, yuborish va jurnalga yozish.
Kunlik hisobot va tizim holati (admin) xabarlari ham shu yerda."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta

import pandas as pd
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from uzma.alerts import messages as msg
from uzma.alerts.rules import Alert, evaluate_disclosures, evaluate_rules
from uzma.alerts.telegram import TelegramClient, TelegramError
from uzma.config import TASHKENT, Settings, get_settings
from uzma.database import utcnow
from uzma.models.db import AlertLog, AlertRule, Dividend, Fact, IngestRun, WatchItem
from uzma.service import market_state

log = logging.getLogger(__name__)
WEEKDAYS = ["dushanba", "seshanba", "chorshanba", "payshanba", "juma", "shanba", "yakshanba"]
TRADE_ENDPOINT = "iuzse/trade-results"


def now_tashkent() -> datetime:
    return datetime.now(TASHKENT).replace(tzinfo=None)


def watch_map(items) -> dict[int, set[str]]:
    out: dict[int, set[str]] = {}
    for w in items:
        out.setdefault(w.chat_id, set()).add(w.isin)
    return out


def collect_alerts(sf, settings: Settings, now: datetime) -> list[Alert]:
    state = market_state(sf, settings, use_cache=False)
    with sf() as s:
        rules = s.execute(select(AlertRule).where(AlertRule.active.is_(True))).scalars().all()
        watch = s.execute(select(WatchItem)).scalars().all()
        since = now - timedelta(days=7)
        facts = s.execute(select(Fact).where(Fact.pub_date >= since)).scalars().all()
        divs = s.execute(select(Dividend).where(Dividend.pub_date >= since)).scalars().all()
        s.expunge_all()
    alerts: list[Alert] = []
    if state is not None:
        alerts += evaluate_rules(rules, state["metrics"], state["bars"], state["as_of"], watch_map(watch))
        secs = state["secs"]
    else:
        secs = pd.DataFrame(columns=["isin", "ticker", "organization_id"])
    if settings.news_enabled:
        # 4.5: faqat muhim faktlar darhol (qolganlari kunlik hisobotda) + muhim yangiliklar
        from uzma.news.alerts import fact_importance, news_alerts
        facts = [f for f in facts if fact_importance(f.fact_number) >= settings.news_alert_importance]
    alerts += evaluate_disclosures(watch, secs, facts, divs, now)
    if settings.news_enabled and len(secs):
        org_of = dict(zip(secs["isin"], secs["organization_id"], strict=False))
        tickers_of: dict[int, list[str]] = {}
        for t, o in secs[["ticker", "organization_id"]].itertuples(index=False):
            if o == o and o is not None:
                tickers_of.setdefault(int(o), []).append(t)
        alerts += news_alerts(sf, settings, watch, org_of, tickers_of, utcnow())
    # bitta chat ichida bir xil kalit (masalan, HMKB va HMKBP bitta kompaniya) — bitta xabar
    uniq: dict[tuple[int, str], Alert] = {}
    for a in alerts:
        uniq.setdefault((a.chat_id, a.key), a)
    return list(uniq.values())


def dispatch(sf, tg: TelegramClient, alerts: list[Alert], settings: Settings) -> dict:
    stats = {"candidates": len(alerts), "sent": 0, "already_sent": 0, "not_allowed": 0, "errors": 0}
    allowed = settings.allowed_chat_ids
    with sf() as s:
        sent = {(c, k) for c, k in s.execute(select(AlertLog.chat_id, AlertLog.dedup_key))}
    for a in alerts:
        if (a.chat_id, a.key) in sent:
            stats["already_sent"] += 1
            continue
        if not tg.dry_run and a.chat_id not in allowed:
            stats["not_allowed"] += 1
            continue
        try:
            tg.send_message(a.chat_id, a.text)
        except TelegramError as e:
            log.warning("Xabar yuborilmadi (chat %s, %s): %s", a.chat_id, a.key, e)
            stats["errors"] += 1
            continue  # jurnalga yozilmaydi -> keyingi safar qayta uriniladi
        stats["sent"] += 1
        if tg.dry_run:
            continue
        try:
            with sf.begin() as s:
                s.add(AlertLog(chat_id=a.chat_id, rule_id=a.rule_id, kind=a.kind, dedup_key=a.key,
                               text=a.text, sent_at=utcnow()))
        except IntegrityError:
            pass  # parallel jarayon allaqachon yozgan
    return stats


def run_alerts(sf, tg: TelegramClient, settings: Settings | None = None,
               now: datetime | None = None) -> dict:
    settings = settings or get_settings()
    now = now or now_tashkent()
    alerts = collect_alerts(sf, settings, now) + check_health(sf, settings, now)
    return dispatch(sf, tg, alerts, settings)


# --- kunlik hisobot -------------------------------------------------------------------------
def build_summary(state: dict, watch_isins: set[str], facts_today: list, tickers_of_org: dict,
                  news_today: list | None = None) -> str:
    m, bars, as_of = state["metrics"], state["bars"], state["as_of"]
    b = bars[(pd.to_datetime(bars["date"]).dt.date == as_of) & bars["traded"]]
    lines = [f"📋 <b>Kunlik hisobot — {as_of.isoformat()} ({WEEKDAYS[as_of.weekday()]})</b>",
             f"Savdo hajmi: <b>{msg.som(b['value'].sum())} so'm</b>, "
             f"{int(b['trades_count'].sum())} ta bitim, {b['isin'].nunique()} ta aksiya (asosiy savdo, G1)."]
    today = m[m["last_trade_date"] == as_of]
    vals = dict(zip(b["isin"], b["value"], strict=False))
    top = today.assign(v=today["isin"].map(vals)).sort_values("v", ascending=False).head(5)
    lines.append("\n<b>Eng faol (bugungi hajm):</b>")
    for i, r in enumerate(top.to_dict(orient="records"), 1):
        lines.append(f"{i}. {msg.name(r)} — {msg.som(r['v'])} so'm, {msg.num(r['last_close'])} "
                     f"({msg.pct(r['chg_1d'])})")
    liquid = today[(today["traded_share_30"] >= 0.5) & today["chg_1d"].notna()].sort_values("chg_1d")
    if len(liquid):
        lines.append("\n<b>Likvidlar orasida eng ko'p o'zgarganlar:</b>")
        for r in liquid.tail(3).iloc[::-1].to_dict(orient="records"):
            if r["chg_1d"] > 0:
                lines.append(f"📈 {msg.name(r)} {msg.pct(r['chg_1d'])}")
        for r in liquid.head(3).to_dict(orient="records"):
            if r["chg_1d"] < 0:
                lines.append(f"📉 {msg.name(r)} {msg.pct(r['chg_1d'])}")
    if watch_isins:
        lines.append("\n<b>Kuzatuvingizda:</b>")
        w = m[m["isin"].isin(watch_isins)].sort_values("ticker")
        for r in w.to_dict(orient="records"):
            traded = r["last_trade_date"] == as_of
            lines.append(f"• {msg.name(r)}: {msg.num(r['last_close'])} so'm"
                         + (f" ({msg.pct(r['chg_1d'])})" if traded else
                            f" — bugun savdo bo'lmadi (oxirgi: {r['last_trade_date']})"))
    if facts_today:
        lines.append(f"\n<b>Kuzatuvdagi kompaniyalarning bugungi faktlari:</b> {len(facts_today)} ta")
        for f in facts_today[:5]:
            t = ", ".join(tickers_of_org.get(f.organization_id, []))
            lines.append(f"• {msg.escape(t)}: {msg.escape(f.short_title or f.title or '')}")
    if news_today:
        lines.append("\n<b>Kuzatuvdagi kompaniyalar haqida yangiliklar</b> (avtomatik tahlil):")
        for title, impact, importance, org in news_today:
            t = ", ".join(tickers_of_org.get(org, []))
            lines.append(f"• {msg.escape(t)}: {msg.escape(title[:140])} — {impact}, {importance}/5")
    lines.append(msg.footer(as_of))
    return "\n".join(lines)


def summary_alerts(sf, settings: Settings, now: datetime, chats: list[int], force: bool = False
                   ) -> list[Alert]:
    state = market_state(sf, settings, use_cache=False)
    if state is None:
        return []
    if state["as_of"] != now.date() and not force:
        log.info("Bugun (%s) savdo ma'lumoti yo'q — kunlik hisobot yuborilmaydi", now.date())
        return []
    secs = state["secs"]
    tickers_of: dict[int, list[str]] = {}
    for t, o in secs[["ticker", "organization_id"]].itertuples(index=False):
        if o == o and o is not None:
            tickers_of.setdefault(int(o), []).append(t)
    org_of = dict(zip(secs["isin"], secs["organization_id"], strict=False))
    start = datetime.combine(state["as_of"], datetime.min.time())
    with sf() as s:
        watch = watch_map(s.execute(select(WatchItem)).scalars().all())
        facts = s.execute(select(Fact).where(Fact.pub_date >= start)
                          .order_by(Fact.pub_date.desc())).scalars().all()
        s.expunge_all()
    out = []
    for chat in chats:
        isins = watch.get(chat, set())
        orgs = {int(org_of[i]) for i in isins if org_of.get(i) == org_of.get(i) and org_of.get(i)}
        news = []
        if settings.news_enabled:
            from uzma.news.alerts import news_for_summary
            news = news_for_summary(sf, orgs, start - timedelta(hours=5))
        text = build_summary(state, isins, [f for f in facts if f.organization_id in orgs], tickers_of,
                             news)
        out.append(Alert(chat, "summary", f"summary:{state['as_of'].isoformat()}", text))
    return out


def send_daily_summary(sf, tg: TelegramClient, settings: Settings | None = None,
                       now: datetime | None = None, force: bool = False,
                       chats: list[int] | None = None) -> dict:
    settings = settings or get_settings()
    now = now or now_tashkent()
    chats = chats if chats is not None else sorted(settings.allowed_chat_ids)
    alerts = summary_alerts(sf, settings, now, chats, force)
    if force:  # qo'lda so'ralgan — takror yuborishga ruxsat
        for a in alerts:
            a.key = f"{a.key}:manual:{now:%H%M%S}"
    return dispatch(sf, tg, alerts, settings)


# --- tizim holati (admin) ---------------------------------------------------------------------
def check_health(sf, settings: Settings, now: datetime) -> list[Alert]:
    admin = settings.admin_chat_id
    if admin is None:
        return []
    out = []
    with sf() as s:
        last3 = s.execute(select(IngestRun).where(IngestRun.endpoint == TRADE_ENDPOINT)
                          .order_by(IngestRun.id.desc()).limit(3)).scalars().all()
        last_ok = s.scalar(select(IngestRun.finished_at).where(IngestRun.status == "ok")
                           .order_by(IngestRun.finished_at.desc()).limit(1))
    if len(last3) == 3 and all(r.status == "error" for r in last3):
        err = (last3[0].error or "")[:300]
        out.append(Alert(admin, "admin", f"admin:errors:{last3[0].id}",
                         f"⚠️ <b>Tizim:</b> savdolarni yuklash ketma-ket 3 marta xato bilan tugadi.\n"
                         f"Oxirgisi: {msg.escape(err)}\n`uzma status` bilan tekshiring."))
    if settings.news_enabled:
        from uzma.news.alerts import disabled_source_alerts
        out += disabled_source_alerts(sf, admin)
    if last_ok is not None:
        from uzma.alerts.rules import utc_to_tashkent_naive
        last_local = utc_to_tashkent_naive(last_ok)
        age = now - last_local
        if age > timedelta(hours=settings.stale_data_hours):
            out.append(Alert(admin, "admin", f"admin:stale:{now.date().isoformat()}",
                             f"⚠️ <b>Tizim:</b> ma'lumot {int(age.total_seconds() // 3600)} soatdan beri "
                             f"muvaffaqiyatli yangilanmagan (oxirgi: {last_local:%Y-%m-%d %H:%M})."))
    return out
