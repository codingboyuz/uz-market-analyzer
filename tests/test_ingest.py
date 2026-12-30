from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import func, select

from tests.conftest import FakeOpenInfo, trade
from uzma.config import TASHKENT
from uzma.ingest import reference, trades
from uzma.models.db import DailyBar, IngestRun, Security, Trade

A, B = "UZ7000000001", "UZ7000000002"

DAYS = {
    "2026-03-02": [  # dushanba
        trade(A, "AAA", "2026-03-02T10:00:00", 100, 10),
        trade(A, "AAA", "2026-03-02T11:00:00", 110, 5),
        trade(A, "AAA", "2026-03-02T11:00:00", 110, 5),  # haqiqiy dublikat savdo
        trade(A, "AAA", "2026-03-02T12:00:00", 105, 1),
        trade(B, "BBB", "2026-03-02T10:30:00", "2000.5", "3"),
    ],
    "2026-03-03": [trade(A, "AAA", "2026-03-03T10:00:00", 120, 2)],  # B savdo qilinmadi
    "2026-03-04": [trade(B, "BBB", f"2026-03-04T10:{i // 60:02d}:{i % 60:02d}", 2100, 1) for i in range(250)],
}
NIGHT = datetime(2026, 3, 10, 22, 0, tzinfo=TASHKENT)


def run_backfill(sf, settings, fake, now=NIGHT):
    with fake.client(settings) as c:
        return trades.backfill(sf, c, date(2026, 3, 1), date(2026, 3, 5), settings=settings,
                               now=lambda: now)


def test_backfill_stores_trades_and_bars(sf, settings):
    stats = run_backfill(sf, settings, FakeOpenInfo(DAYS))
    assert stats["errors"] == 0 and stats["days"] == 5
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(Trade)) == 256
        bar = s.get(DailyBar, (A, date(2026, 3, 2)))
        assert (bar.open, bar.high, bar.low, bar.close) == (100, 110, 100, 105)
        assert bar.trades_count == 4 and bar.volume == 21 and bar.traded
        # B 3-mart savdo qilinmagan -> traded=False, narx to'ldirilmagan
        gap = s.get(DailyBar, (B, date(2026, 3, 3)))
        assert gap is not None and gap.traded is False and gap.close is None
        # dam olish kuni (1-mart, yakshanba) bar yo'q
        assert s.get(DailyBar, (A, date(2026, 3, 1))) is None
        assert s.get(DailyBar, (B, date(2026, 3, 2))).close == Decimal("2000.5")
        sec = s.get(Security, A)
        assert sec.ticker == "AAA" and sec.first_trade_date == date(2026, 3, 2)
        # UTC da saqlangan
        t = s.scalars(select(Trade).where(Trade.isin == A).order_by(Trade.seq)).first()
        assert t.trade_datetime == datetime(2026, 3, 2, 5, 0)


def test_backfill_is_idempotent_and_resumable(sf, settings):
    fake = FakeOpenInfo(DAYS)
    run_backfill(sf, settings, fake)
    calls_first = len(fake.calls)
    stats = run_backfill(sf, settings, fake)
    assert stats["skipped"] == 5 and stats["days"] == 0
    assert len(fake.calls) == calls_first  # tayyor kunlar qayta so'ralmaydi
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(Trade)) == 256


def test_reingest_same_day_no_duplicates(sf, settings):
    fake = FakeOpenInfo(DAYS)
    with fake.client(settings) as c:
        for _ in range(2):
            trades.ingest_day(sf, c, date(2026, 3, 2), "STK", "update")
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(Trade)) == 5


def test_backfill_stops_outside_window(sf, settings):
    noon = datetime(2026, 3, 10, 12, 0, tzinfo=TASHKENT)
    stats = run_backfill(sf, settings, FakeOpenInfo(DAYS), now=noon)
    assert stats["stopped_by_window"] and stats["days"] == 0


def test_window_logic(settings):
    f = trades.in_backfill_window
    assert f(datetime(2026, 1, 1, 20, 0, tzinfo=TASHKENT), settings)
    assert f(datetime(2026, 1, 1, 7, 59, tzinfo=TASHKENT), settings)
    assert not f(datetime(2026, 1, 1, 8, 0, tzinfo=TASHKENT), settings)
    assert not f(datetime(2026, 1, 1, 15, 0, tzinfo=TASHKENT), settings)


def test_update_refetches_non_final_days(sf, settings):
    fake = FakeOpenInfo(DAYS)
    # 4-mart kunduzi (savdo davomida) yangilash -> 4-mart yakuniy emas
    day_time = datetime(2026, 3, 4, 12, 0, tzinfo=TASHKENT)
    with fake.client(settings) as c:
        trades.update(sf, c, settings=settings, now=lambda: day_time)
    with sf() as s:
        assert date(2026, 3, 4) not in trades.done_days(s, "STK", date(2026, 3, 1),
                                                        date(2026, 3, 5))
    # ertasi kuni 4-mart yana o'qiladi
    next_day = datetime(2026, 3, 5, 12, 0, tzinfo=TASHKENT)
    with fake.client(settings) as c:
        stats = trades.update(sf, c, settings=settings, now=lambda: next_day)
    assert stats["from"] <= "2026-03-04"
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(Trade)
                        .where(Trade.trade_date == date(2026, 3, 4))) == 250


def test_failed_day_logged_and_continues(sf, settings):
    class Broken(FakeOpenInfo):
        def handler(self, request):
            if "2026-03-03" in str(request.url):
                import httpx
                return httpx.Response(404)
            return super().handler(request)

    stats = run_backfill(sf, settings, Broken(DAYS))
    assert stats["errors"] == 1 and stats["days"] == 4
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(IngestRun)
                        .where(IngestRun.status == "error")) == 1


def test_refresh_securities_from_screener(sf, settings):
    with FakeOpenInfo({}).client(settings) as c:
        n = reference.refresh_securities(sf, c)
    assert n == 3
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(Security)) == 3


def test_negotiated_trades_excluded_from_bars(sf, settings):
    days = {"2026-03-02": [
        trade(A, "AAA", "2026-03-02T10:00:00", 100, 10),
        trade(A, "AAA", "2026-03-02T11:00:00", 1, 1_000_000, board="NC"),  # blok bitim
        trade(B, "BBB", "2026-03-02T12:00:00", 500, 1_000_000, board="NC"),  # faqat NC
    ]}
    with FakeOpenInfo(days).client(settings) as c:
        trades.ingest_day(sf, c, date(2026, 3, 2), "STK", "update")
    with sf() as s:
        assert s.scalar(select(func.count()).select_from(Trade)) == 3  # xom savdolar saqlanadi
        bar = s.get(DailyBar, (A, date(2026, 3, 2)))
        assert (bar.low, bar.close, bar.value, bar.trades_count) == (100, 100, 1000, 1)
        assert s.get(DailyBar, (B, date(2026, 3, 2))) is None
    with sf.begin() as s:
        assert trades.rebuild_bars(s, "STK", date(2026, 3, 1), date(2026, 3, 5)) == 1
    with sf() as s:
        assert s.get(DailyBar, (A, date(2026, 3, 2))).value == 1000


def test_backfill_chunked_newest_first(sf, settings):
    """Worker uchun: bir ishda ko'pi bilan N kun, eng yangi yetishmagan kunlardan boshlab."""
    fake = FakeOpenInfo(DAYS)
    with fake.client(settings) as c:
        st = trades.backfill(sf, c, date(2026, 3, 1), date(2026, 3, 5), settings=settings,
                             now=lambda: NIGHT, max_days=2, newest_first=True)
    assert st["days"] == 2 and st["remaining"] == 3
    with sf() as s:
        done = trades.done_days(s, "STK", date(2026, 3, 1), date(2026, 3, 5))
    assert done == {date(2026, 3, 5), date(2026, 3, 4)}
