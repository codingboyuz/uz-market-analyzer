"""Savdolarni kunma-kun yuklash (backfill va inkremental update).

Idempotentlik: bir kunning barcha savdolari to'liq o'qilgandan keyingina (count tekshiruvi)
o'sha kun uchun bazadagi yozuvlar bitta tranzaksiyada almashtiriladi. Qayta ishga tushirish
dublikat yaratmaydi.
"""

from __future__ import annotations

import logging
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta

import pandas as pd
from sqlalchemy import and_, delete, func, select
from sqlalchemy.orm import Session, sessionmaker

from uzma.clients.openinfo import OpenInfoClient
from uzma.config import TASHKENT, Settings, get_settings
from uzma.database import utcnow
from uzma.models.db import DailyBar, IngestRun, Security, Trade
from uzma.models.schemas import TradeRecord, parse_many

log = logging.getLogger(__name__)
ENDPOINT = "iuzse/trade-results"


class IncompleteFetch(Exception):
    """API `count` bilan o'qilgan yozuvlar soni mos kelmadi."""


@dataclass
class DayResult:
    day: date
    trades: int
    securities: int


def now_tashkent() -> datetime:
    return datetime.now(TASHKENT)


def in_backfill_window(now: datetime, settings: Settings) -> bool:
    """Fair use: katta yuklash faqat Toshkent vaqti bilan kechasi (default 20:00–08:00)."""
    h = now.astimezone(TASHKENT).hour
    start, end = settings.backfill_window_start_hour, settings.backfill_window_end_hour
    return h >= start or h < end if start > end else start <= h < end


# --- API -> yozuvlar -------------------------------------------------------
def count_tolerance(count: int) -> int:
    """API sahifalashi bir xil vaqtli savdolarda barqaror emas: kun bo'yicha yig'indi `count` dan
    1–2 ta farq qilishi kuzatilgan (2026-12-01: count=7779, o'qildi=7780). Shunday kichik farq
    qabul qilinadi (ogohlantirish bilan), katta farq — xato."""
    return max(2, count // 1000)


def surplus_tolerance(count: int) -> int:
    """Ortiqcha qatorlar (o'qildi > count) uchun chegara. trade-results'da yozuv ID'si yo'q va
    filtr/ordering parametrlari e'tiborsiz qoldiriladi: bir xil vaqtli savdolar sahifa chegarasida
    takrorlanadi (2024-06-13: count=2906, o'qildi=2909, natija har safar bir xil). Qaysi qator
    ortiqcha ekanini aniqlab bo'lmaydi, shuning uchun 1.5% gacha ortiqcha ogohlantirish bilan
    qabul qilinadi (kuzatilgan eng katta: 0.95%). Kamchilik uchun qattiq `count_tolerance` qoladi."""
    return max(count_tolerance(count), count * 15 // 1000)


def within_tolerance(read: int, count: int) -> bool:
    diff = read - count
    return diff <= surplus_tolerance(count) if diff > 0 else -diff <= count_tolerance(count)


def fetch_day(client: OpenInfoClient, day: date, market: str) -> tuple[list[TradeRecord], str | None]:
    """Kun savdolari va (agar bo'lsa) sifat ogohlantirishi."""
    d = day.isoformat()
    note = None
    for attempt in (1, 2):
        rows, count = client.trade_results(d, d, market)
        if count is None or len(rows) == count:
            break
        log.warning("%s: count=%s, o'qildi=%s (urinish %s)", d, count, len(rows), attempt)
        if within_tolerance(len(rows), count):
            # API'ning doimiy ±1–2 farqi: qayta so'rash bir xil natija beradi (so'rovlar 2× ko'payadi)
            break
    if count is None and not rows:
        # sxemasi buzilgan/bo'sh javob: "savdo yo'q" deb qabul qilsak, yuklangan kun o'chib ketadi
        raise IncompleteFetch(f"{d}: bo'sh javob (count yo'q) — kun qayta so'raladi")
    if count is not None and len(rows) != count:
        if not within_tolerance(len(rows), count):
            raise IncompleteFetch(f"{d}: count={count}, o'qildi={len(rows)}")
        note = f"ogohlantirish: count={count}, o'qildi={len(rows)} (API sahifalash farqi)"
    records, _bad = parse_many(TradeRecord, rows)  # yaroqsizlar parse_many ichida logga yoziladi
    # API yangidan eskiga tartiblaydi -> xronologik tartibga keltiramiz (barqaror)
    records.reverse()
    records.sort(key=lambda r: r.trade_datetime)
    wrong_day = [r for r in records if r.trade_date != day]
    if wrong_day:
        log.warning("%s: %d ta yozuv boshqa sanaga tegishli, tashlandi", d, len(wrong_day))
        records = [r for r in records if r.trade_date == day]
    return records, note


def to_trade_rows(records: list[TradeRecord]) -> list[dict]:
    seen: Counter = Counter()
    out = []
    for seq, r in enumerate(records):
        utc_dt = r.local_dt.astimezone(UTC).replace(tzinfo=None)
        key = (r.isin_code, utc_dt, r.trade_price, r.trade_quantity, r.board_id)
        dup_idx = seen[key]
        seen[key] += 1
        out.append(
            dict(isin=r.isin_code, market_id=r.market_id, board_id=r.board_id,
                 trade_date=r.trade_date, trade_datetime=utc_dt, seq=seq, dup_idx=dup_idx,
                 price=r.trade_price, quantity=r.trade_quantity, value=r.value)
        )
    return out


# Narx va likvidlik faqat asosiy savdo rejimidan (ochiq buyurtmalar kitobi) hisoblanadi.
# `NC` (kelishilgan/blok bitimlar) va boshqa rejimlar `trades` da saqlanadi, lekin bar'larga
# kirmaydi: masalan 2026-12-15 da GRBK bozorda 3500–4000 so'm turganda NC da 100 so'mdan
# 300 mlrd so'mlik bitim bo'lgan — bu narxni ham, likvidlikni ham buzadi.
PRICE_BOARDS = frozenset({"G1"})


def aggregate_bars(rows: list[dict], boards: frozenset[str] = PRICE_BOARDS) -> list[dict]:
    """Savdolardan kunlik OHLC (rows xronologik tartibda bo'lishi kerak)."""
    by_isin: dict[str, list[dict]] = defaultdict(list)
    for row in rows:
        if row["board_id"] in boards:
            by_isin[row["isin"]].append(row)
    bars = []
    for isin, ts in by_isin.items():
        prices = [t["price"] for t in ts]
        bars.append(
            dict(isin=isin, date=ts[0]["trade_date"], open=prices[0], high=max(prices),
                 low=min(prices), close=prices[-1], volume=sum(t["quantity"] for t in ts),
                 value=sum(t["value"] for t in ts), trades_count=len(ts), traded=True)
        )
    return bars


# --- bazaga yozish -----------------------------------------------------------
def upsert_securities(session: Session, records: Iterable[TradeRecord], day: date) -> None:
    latest: dict[str, TradeRecord] = {}
    for r in records:
        latest[r.isin_code] = r
    for isin, r in latest.items():
        sec = session.get(Security, isin)
        if sec is None:
            sec = Security(isin=isin)
            session.add(sec)
        sec.ticker = r.ticker or sec.ticker
        sec.short_name = r.issuer_short_name or sec.short_name
        sec.full_name = r.issuer_full_name or sec.full_name
        sec.stock_type = r.stock_type or sec.stock_type
        sec.market_id = r.market_id
        sec.first_trade_date = min(filter(None, [sec.first_trade_date, day]))
        sec.last_trade_date = max(filter(None, [sec.last_trade_date, day]))
        sec.updated_at = utcnow()


def store_day(session: Session, day: date, market: str, records: list[TradeRecord]) -> DayResult:
    rows = to_trade_rows(records)
    if not rows:
        stored = session.scalar(select(func.count()).select_from(Trade).where(
            and_(Trade.market_id == market, Trade.trade_date == day)))
        if stored:
            # API vaqtincha bo'sh qaytardi: bazadagi to'liq kunni bo'sh bilan almashtirmaymiz
            raise IncompleteFetch(f"{day}: API bo'sh, bazada {stored} ta savdo bor — o'zgartirilmadi")
    isins_today = {r["isin"] for r in rows}
    session.execute(delete(Trade).where(and_(Trade.market_id == market, Trade.trade_date == day)))
    # shu bozordagi qog'ozlarning shu kungi bar'larini o'chiramiz (keyin qayta yoziladi)
    market_isins = select(Security.isin).where(Security.market_id == market)
    session.execute(delete(DailyBar).where(and_(DailyBar.date == day,
                                                DailyBar.isin.in_(market_isins))))
    session.execute(delete(DailyBar).where(and_(DailyBar.date == day,
                                                DailyBar.isin.in_(isins_today))))
    if rows:
        session.execute(Trade.__table__.insert(), rows)
        bars = aggregate_bars(rows)
        if bars:
            session.execute(DailyBar.__table__.insert(), bars)
        upsert_securities(session, records, day)
    return DayResult(day=day, trades=len(rows), securities=len(isins_today))


def rebuild_bars(session: Session, market: str, start: date, end: date) -> int:
    """Bazadagi savdolardan bar'larni qayta quradi (API'ga murojaat qilmaydi)."""
    cols = [Trade.isin, Trade.board_id, Trade.trade_date, Trade.price, Trade.quantity, Trade.value]
    days = sorted(d for (d,) in session.execute(
        select(Trade.trade_date).where(and_(Trade.market_id == market,
                                            Trade.trade_date.between(start, end))).distinct()))
    n = 0
    for day in days:
        rows = [dict(isin=i, board_id=b, trade_date=d, price=p, quantity=q, value=v)
                for i, b, d, p, q, v in session.execute(
                    select(*cols).where(and_(Trade.market_id == market, Trade.trade_date == day))
                    .order_by(Trade.seq))]
        isins = {r["isin"] for r in rows}
        session.execute(delete(DailyBar).where(and_(DailyBar.date == day, DailyBar.isin.in_(isins))))
        bars = aggregate_bars(rows)
        if bars:
            session.execute(DailyBar.__table__.insert(), bars)
        n += len(bars)
    fill_untraded(session, market, start, end)
    return n


def fill_untraded(session: Session, market: str, start: date, end: date) -> int:
    """Bozor ochiq bo'lgan, lekin qog'oz savdo qilinmagan kunlar uchun `traded=False` bar'lar.

    Narx to'ldirilmaydi (open/close = NULL). Qog'ozning "hayoti": birinchi savdosidan
    oxirgi savdosidan keyingi 365 kungacha.
    """
    sec_rows = session.execute(
        select(Security.isin, Security.first_trade_date, Security.last_trade_date)
        .where(Security.market_id == market)
    ).all()
    if not sec_rows:
        return 0
    isins = [s.isin for s in sec_rows]
    sessions = sorted(
        d for (d,) in session.execute(
            select(Trade.trade_date).where(and_(Trade.market_id == market,
                                                Trade.trade_date.between(start, end)))
            .distinct()
        )
    )
    session.execute(delete(DailyBar).where(and_(DailyBar.traded.is_(False),
                                                DailyBar.isin.in_(isins),
                                                DailyBar.date.between(start, end))))
    if not sessions:
        return 0
    traded = {
        (i, d) for i, d in session.execute(
            select(DailyBar.isin, DailyBar.date).where(and_(DailyBar.isin.in_(isins),
                                                            DailyBar.date.between(start, end)))
        )
    }
    new = []
    for s in sec_rows:
        if s.first_trade_date is None:
            continue
        life_end = s.last_trade_date + timedelta(days=365)
        for d in sessions:
            if s.first_trade_date <= d <= life_end and (s.isin, d) not in traded:
                new.append(dict(isin=s.isin, date=d, open=None, high=None, low=None, close=None,
                                volume=0, value=0, trades_count=0, traded=False))
    if new:
        session.execute(DailyBar.__table__.insert(), new)
    return len(new)


# --- ingest_runs ------------------------------------------------------------
def done_days(session: Session, market: str, start: date, end: date) -> set[date]:
    """Kun yakunlangandan keyin (18:00 Toshkentdan so'ng) muvaffaqiyatli yuklangan kunlar."""
    runs = session.execute(
        select(IngestRun.target_date, func.max(IngestRun.finished_at))
        .where(and_(IngestRun.endpoint == ENDPOINT, IngestRun.market_id == market,
                    IngestRun.status == "ok", IngestRun.target_date.between(start, end)))
        .group_by(IngestRun.target_date)
    ).all()
    out = set()
    for d, finished in runs:
        if finished is None:
            continue
        fin_local = finished.replace(tzinfo=UTC).astimezone(TASHKENT)
        day_closed = datetime(d.year, d.month, d.day, 18, tzinfo=TASHKENT)
        if fin_local >= day_closed:
            out.add(d)
    return out


def _utc_naive(dt: datetime) -> datetime:
    return dt.astimezone(UTC).replace(tzinfo=None)


def ingest_day(
    sf: sessionmaker[Session], client: OpenInfoClient, day: date, market: str, kind: str,
    now: Callable[[], datetime] = now_tashkent,
) -> DayResult:
    started, req0 = _utc_naive(now()), client.request_count
    try:
        records, note = fetch_day(client, day, market)
        with sf.begin() as session:
            res = store_day(session, day, market, records)
            session.add(IngestRun(kind=kind, endpoint=ENDPOINT, market_id=market, target_date=day,
                                  started_at=started, finished_at=_utc_naive(now()), status="ok",
                                  records=res.trades, requests=client.request_count - req0,
                                  error=note))
        return res
    except Exception as e:
        with sf.begin() as session:
            session.add(IngestRun(kind=kind, endpoint=ENDPOINT, market_id=market, target_date=day,
                                  started_at=started, finished_at=_utc_naive(now()), status="error",
                                  requests=client.request_count - req0, error=repr(e)[:2000]))
        raise


def daterange(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def backfill(
    sf: sessionmaker[Session], client: OpenInfoClient, start: date, end: date | None = None,
    market: str = "STK", settings: Settings | None = None,
    now: Callable[[], datetime] = now_tashkent, respect_window: bool = True,
    max_days: int | None = None, newest_first: bool = False,
) -> dict:
    """Tarixiy yuklash. Yakunlangan kunlarni o'tkazib yuboradi, oyna tugasa to'xtaydi
    (keyingi kecha qayta ishga tushirilsa, to'xtagan joyidan davom etadi).
    `max_days` — bitta chaqiruvda ko'pi bilan N kun (worker uchun: boshqa ishlarni to'smaslik);
    `newest_first` — avval eng yangi yetishmagan kunlar."""
    settings = settings or get_settings()
    end = end or (now().date() - timedelta(days=1))
    with sf() as session:
        done = done_days(session, market, start, end)
    todo = [d for d in daterange(start, end) if d not in done]
    if newest_first:
        todo.reverse()
    remaining = len(todo)
    if max_days is not None:
        todo = todo[:max_days]
    log.info("Backfill %s..%s: %d kun kerak (%d tasi tayyor)", start, end, len(todo), len(done))
    stats = {"days": 0, "trades": 0, "skipped": len(done), "stopped_by_window": False,
             "errors": 0, "remaining": remaining}
    for day in todo:
        if respect_window and not in_backfill_window(now(), settings):
            log.warning("Fair use oynasi (%02d:00–%02d:00 Toshkent) tugadi — to'xtatildi. "
                        "Keyinroq qayta ishga tushiring, davom ettiradi.",
                        settings.backfill_window_start_hour, settings.backfill_window_end_hour)
            stats["stopped_by_window"] = True
            break
        try:
            res = ingest_day(sf, client, day, market, "backfill", now)
        except Exception as e:  # noqa: BLE001 — bitta kun xatosi butun jarayonni to'xtatmaydi
            log.error("%s yuklanmadi: %r", day, e)
            stats["errors"] += 1
            continue
        stats["days"] += 1
        stats["remaining"] -= 1
        stats["trades"] += res.trades
        if res.trades:
            log.info("%s: %d savdo, %d qog'oz", day, res.trades, res.securities)
    if stats["days"]:
        with sf.begin() as session:
            fill_untraded(session, market, start, end)
    return stats


def update(
    sf: sessionmaker[Session], client: OpenInfoClient, market: str = "STK",
    settings: Settings | None = None, now: Callable[[], datetime] = now_tashkent,
    max_days: int = 30,
) -> dict:
    """Inkremental yangilash: oxirgi N kun + hali yakuniy yuklanmagan kunlar (maks. 30)."""
    settings = settings or get_settings()
    today = now().date()
    start = today - timedelta(days=max(settings.update_lookback_days, 1) - 1)
    with sf() as session:
        last_done = session.execute(
            select(func.max(IngestRun.target_date)).where(and_(
                IngestRun.endpoint == ENDPOINT, IngestRun.market_id == market,
                IngestRun.status == "ok"))
        ).scalar()
        if last_done is not None:
            final = done_days(session, market, last_done - timedelta(days=max_days), last_done)
            # oxirgi yakuniy kundan keyingi hamma kunlar qayta o'qiladi
            last_final = max(final) if final else last_done - timedelta(days=max_days)
            start = min(start, last_final + timedelta(days=1))
    start = max(start, today - timedelta(days=max_days))
    stats = {"days": 0, "trades": 0, "errors": 0, "from": start.isoformat(),
             "to": today.isoformat()}
    for day in daterange(start, today):
        try:
            res = ingest_day(sf, client, day, market, "update", now)
        except Exception as e:  # noqa: BLE001
            log.error("%s yangilanmadi: %r", day, e)
            stats["errors"] += 1
            continue
        stats["days"] += 1
        stats["trades"] += res.trades
    with sf.begin() as session:
        fill_untraded(session, market, start - timedelta(days=400), today)
    return stats


def load_bars(session: Session, start: date | None = None) -> pd.DataFrame:
    cols = ["isin", "date", "open", "high", "low", "close", "volume", "value", "trades_count",
            "traded"]
    q = select(*(getattr(DailyBar, c) for c in cols))
    if start:
        q = q.where(DailyBar.date >= start)
    df = pd.DataFrame(session.execute(q).all(), columns=cols)
    if df.empty:
        return df
    for c in ("open", "high", "low", "close", "volume", "value"):
        df[c] = pd.to_numeric(df[c], errors="coerce").astype(float)
    df["date"] = pd.to_datetime(df["date"])
    return df
