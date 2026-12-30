import json
import logging
import threading
from datetime import date, datetime, timedelta
from unittest import mock

import httpx
import pytest

from uzma import service
from uzma.alerts import bot
from uzma.alerts.service import check_health, run_alerts, summary_alerts
from uzma.alerts.telegram import TelegramClient, TelegramError, redact, split_message
from uzma.config import Settings
from uzma.database import utcnow
from uzma.logging_setup import setup_logging
from uzma.models.db import AlertLog, AlertRule, DailyBar, Fact, IngestRun, Security, WatchItem

CHAT, OTHER = 111, 999
TOKEN = "123456:ABCdef_secret"


@pytest.fixture(autouse=True)
def _clear_cache():
    service._market_cache.update(key=None, value=None)


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(database_url=f"sqlite:///{tmp_path / 'test.db'}", _env_file=None,
                    telegram_allowed_chat_ids=f"{CHAT}", telegram_admin_chat_id=str(CHAT),
                    cbu_policy_rate=0.14)


def sessions(n: int, end: date) -> list[date]:
    out, d = [], end
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out[::-1]


@pytest.fixture
def market(sf):
    """AAA: 40 sessiya 100 so'm, oxirgi kuni 112 (+12%) va hajm 5x. BBB: bugun savdo yo'q."""
    days = sessions(40, date.today())
    with sf.begin() as s:
        s.add(Security(isin="UZ0000000AAA", ticker="AAA", short_name="Alfa AJ", stock_type="01",
                       market_id="STK", organization_id=1, first_trade_date=days[0]))
        s.add(Security(isin="UZ0000000AAP", ticker="AAAP", short_name="Alfa AJ", stock_type="02",
                       market_id="STK", organization_id=1, first_trade_date=days[0]))
        s.add(Security(isin="UZ0000000BBB", ticker="BBB", short_name="Beta AJ", stock_type="01",
                       market_id="STK", organization_id=2, first_trade_date=days[0]))
        for i, d in enumerate(days):
            last = i == len(days) - 1
            px = 112 if last else 100
            s.add(DailyBar(isin="UZ0000000AAA", date=d, open=px, high=px, low=px, close=px,
                           volume=10, value=5_000_000 if last else 1_000_000, trades_count=5,
                           traded=True))
            s.add(DailyBar(isin="UZ0000000AAP", date=d, open=50, high=50, low=50, close=50, volume=1,
                           value=50, trades_count=1, traded=True))
            s.add(DailyBar(isin="UZ0000000BBB", date=d, open=None if last else 10, high=None,
                           low=None, close=None if last else 10, volume=0 if last else 5,
                           value=0 if last else 50, trades_count=0 if last else 1, traded=not last))
        s.add(IngestRun(kind="update", endpoint="iuzse/trade-results", market_id="STK",
                        target_date=days[-1], started_at=utcnow(), finished_at=utcnow(),
                        status="ok", records=1, requests=1))
    return days


class FakeTelegram:
    def __init__(self, fail_first_429=False):
        self.sent: list[dict] = []
        self.fail = fail_first_429
        self.updates: list[list[dict]] = []
        self.stop: threading.Event | None = None

    def handler(self, request: httpx.Request) -> httpx.Response:
        method = request.url.path.rsplit("/", 1)[-1]
        body = json.loads(request.content or b"{}")
        if method == "sendMessage":
            if self.fail:
                self.fail = False
                return httpx.Response(429, json={"ok": False, "description": "Too Many Requests",
                                                 "parameters": {"retry_after": 3}})
            self.sent.append(body)
            return httpx.Response(200, json={"ok": True, "result": {"message_id": 1}})
        if method == "getUpdates":
            if not self.updates:
                if self.stop:
                    self.stop.set()
                return httpx.Response(200, json={"ok": True, "result": []})
            return httpx.Response(200, json={"ok": True, "result": self.updates.pop(0)})
        return httpx.Response(404, json={"ok": False, "description": "not found"})

    def client(self, sleeps=None) -> TelegramClient:
        return TelegramClient(TOKEN, transport=httpx.MockTransport(self.handler),
                              sleep=(sleeps.append if sleeps is not None else lambda s: None))


def add_rule(sf, kind, isin, threshold, chat=CHAT, created=None):
    with sf.begin() as s:
        r = AlertRule(chat_id=chat, kind=kind, isin=isin, threshold=threshold, active=True,
                      created_at=created or utcnow() - timedelta(days=1))
        s.add(r)
        s.flush()
        return r.id


def test_rules_fire_once_and_respect_allowlist(sf, settings, market):
    add_rule(sf, "price_above", "UZ0000000AAA", 110)
    add_rule(sf, "price_below", "UZ0000000AAA", 90)  # kesib o'tilmagan
    add_rule(sf, "day_move", "UZ0000000AAA", 10)
    add_rule(sf, "volume_spike", "UZ0000000AAA", 3)
    add_rule(sf, "day_move", "UZ0000000BBB", 1)  # bugun savdo yo'q -> xabar yo'q
    add_rule(sf, "day_move", "UZ0000000AAA", 5, chat=OTHER)  # ruxsatsiz chat
    fake = FakeTelegram()
    with fake.client() as tg:
        st = run_alerts(sf, tg, settings)
        assert st["sent"] == 3 and st["not_allowed"] == 1
        texts = [m["text"] for m in fake.sent]
        assert any("110 so'm darajasidan yuqoriga" in t for t in texts)
        assert any("+12.0%" in t for t in texts)
        assert any("5.0 barobar" in t for t in texts)
        assert all("openinfo.uz" in t and "maslahati emas" in t for t in texts)
        assert all(m["chat_id"] == CHAT and m["parse_mode"] == "HTML" for m in fake.sent)
        st2 = run_alerts(sf, tg, settings)  # takror yuborilmaydi
        assert st2["sent"] == 0 and st2["already_sent"] == 3
    with sf() as s:
        assert s.query(AlertLog).count() == 3


def test_rule_created_after_session_does_not_fire(sf, settings, market):
    add_rule(sf, "day_move", "UZ0000000AAA", 5, created=utcnow() + timedelta(days=3))
    fake = FakeTelegram()
    with fake.client() as tg:
        assert run_alerts(sf, tg, settings)["sent"] == 0


def test_watchlist_wide_rule(sf, settings, market):
    with sf.begin() as s:
        s.add(WatchItem(chat_id=CHAT, isin="UZ0000000AAA", created_at=utcnow()))
        s.add(WatchItem(chat_id=CHAT, isin="UZ0000000BBB", created_at=utcnow()))
    add_rule(sf, "day_move", None, 5)
    fake = FakeTelegram()
    with fake.client() as tg:
        assert run_alerts(sf, tg, settings)["sent"] == 1  # faqat AAA (BBB bugun savdosiz)


def test_new_facts_for_watched_company_only_after_watch(sf, settings, market):
    now = datetime.now()
    with sf.begin() as s:
        s.add(WatchItem(chat_id=CHAT, isin="UZ0000000AAA", created_at=utcnow() - timedelta(hours=1)))
        s.add(WatchItem(chat_id=CHAT, isin="UZ0000000AAP", created_at=utcnow() - timedelta(hours=1)))
        s.add(Fact(id=1, object_id=5, organization_id=1, fact_number=32, title="Dividend qarori",
                   pub_date=now + timedelta(hours=10), link="https://openinfo.uz/facts/32/5"))
        s.add(Fact(id=2, organization_id=1, fact_number=32, title="Eski fakt",
                   pub_date=now - timedelta(days=2)))
        s.add(Fact(id=3, organization_id=2, fact_number=32, title="Boshqa kompaniya",
                   pub_date=now + timedelta(hours=10)))
        # kam muhim fakt (tur 6, muhimlik 3) darhol emas — kunlik hisobotga
        s.add(Fact(id=4, organization_id=1, fact_number=6, title="Yig'ilish qarori",
                   pub_date=now + timedelta(hours=10)))
    fake = FakeTelegram()
    with fake.client() as tg:
        st = run_alerts(sf, tg, settings)
    assert st["sent"] == 1  # AAA va AAAP bitta kompaniya -> bitta xabar
    assert "AAA, AAAP" in fake.sent[0]["text"] and "Dividend qarori" in fake.sent[0]["text"]


def test_telegram_retry_after_and_redaction():
    sleeps: list[float] = []
    fake = FakeTelegram(fail_first_429=True)
    with fake.client(sleeps) as tg:
        tg.send_message(CHAT, "salom")
    assert sleeps == [3.0] and len(fake.sent) == 1

    def bad(request):
        return httpx.Response(400, json={"ok": False, "description": f"bad url /bot{TOKEN}/x"})
    tg = TelegramClient(TOKEN, transport=httpx.MockTransport(bad), sleep=lambda s: None)
    with pytest.raises(TelegramError) as e:
        tg.send_message(CHAT, "x")
    assert TOKEN not in str(e.value) and "bot***" in str(e.value)
    assert redact(f"https://api.telegram.org/bot{TOKEN}/sendMessage").count("***") == 1
    with pytest.raises(TelegramError):
        TelegramClient("")  # tokensiz va dry-run emas


def test_split_message():
    text = "\n".join(f"qator {i} " + "x" * 50 for i in range(200))
    parts = split_message(text, 1000)
    assert all(len(p) <= 1000 for p in parts) and "\n".join(parts) == text


def test_log_redaction(capsys):
    root = logging.getLogger()
    saved, level = root.handlers[:], root.level
    try:
        setup_logging("INFO")
        logging.getLogger("t").info("url https://api.telegram.org/bot%s/getUpdates", TOKEN)
        err = capsys.readouterr().err
    finally:
        root.handlers[:], root.level = saved, level
    assert TOKEN not in err and "bot***" in err


def test_bot_commands(sf, settings, market):
    h = lambda t: bot.handle(sf, settings, CHAT, t)  # noqa: E731
    assert "/watch" in h("/start")
    assert "qo'shildi: AAA" in h("/watch aaa")
    assert "avval qo'shilgan" in h("/watch AAA")
    with mock.patch("uzma.alerts.bot.MAX_WATCH", 1):  # ro'yxat to'la
        assert "avval qo'shilgan" in h("/watch AAA")
        assert "Ko'pi bilan" in h("/watch BBB")
    assert "topilmadi" in h("/watch NOPE")
    assert "112" in h("/list")
    assert "Qoida #1" in h("/above AAA 120")
    assert "Qoida #2: butun kuzatuv ro'yxati — kunlik o'zgarish ±5% dan oshsa" in h("/move 5")
    assert "#1 AAA: narx 120 so'mdan yuqoriga chiqsa" in h("/rules")
    assert "son emas" in h("/below AAA abc")
    assert "o'chirildi" in h("/del 1") and "topilmadi" in h("/del 1")
    assert "topilmadi" in bot.handle(sf, settings, OTHER, "/del 2")  # boshqa chat qoidasi
    assert "P/E" in h("/stock@uzma_bot AAA") and "maslahati emas" in h("/stock AAA")
    assert "Noma'lum" in h("/nima")
    assert "olib tashlandi" in h("/unwatch AAA").lower()


def test_bot_loop_ignores_unauthorized(sf, settings, market):
    fake = FakeTelegram()
    stop = threading.Event()
    fake.stop = stop
    fake.updates = [[
        {"update_id": 1, "message": {"chat": {"id": OTHER}, "text": "/start"}},
        {"update_id": 2, "message": {"chat": {"id": CHAT}, "text": "/help"}},
    ]]
    with fake.client() as tg:
        bot.run_bot(sf, tg, settings, stop)
    assert [m["chat_id"] for m in fake.sent] == [CHAT]


def test_daily_summary(sf, settings, market):
    with sf.begin() as s:
        s.add(WatchItem(chat_id=CHAT, isin="UZ0000000BBB", created_at=utcnow()))
    today = datetime.combine(market[-1], datetime.min.time()).replace(hour=17, minute=15)
    alerts = summary_alerts(sf, settings, today, [CHAT])
    assert len(alerts) == 1
    t = alerts[0].text
    assert "Kunlik hisobot" in t and "AAA" in t and "bugun savdo bo'lmadi" in t
    assert "maslahati emas" in t
    # savdo bo'lmagan kun (masalan bayram) -> yuborilmaydi
    assert summary_alerts(sf, settings, today + timedelta(days=1), [CHAT]) == []


def test_health_checks(sf, settings, market):
    now = datetime.now()
    assert check_health(sf, settings, now) == []
    with sf.begin() as s:
        for _ in range(3):
            s.add(IngestRun(kind="update", endpoint="iuzse/trade-results", market_id="STK",
                            started_at=utcnow(), finished_at=utcnow(), status="error",
                            records=0, requests=1, error="ConnectError"))
    kinds = {a.key.split(":")[1] for a in check_health(sf, settings, now)}
    assert kinds == {"errors"}
    later = now + timedelta(hours=30)
    kinds = {a.key.split(":")[1] for a in check_health(sf, settings, later)}
    assert kinds == {"errors", "stale"}


def test_scheduler_jobs(settings):
    from uzma.config import TASHKENT
    from uzma.scheduler import Jobs, build_scheduler

    sched = build_scheduler(Jobs(None, None, settings), settings)
    jobs = {j.id: j for j in sched.get_jobs()}
    assert set(jobs) == {"intraday", "disclosures", "evening", "nightly", "fundamentals",
                         "news", "news_train", "history", "ml"}
    # tarix: faqat tungi oynada (20:00–07:59); kunduzi 12:00 dan keyingisi — 20:05
    noon = datetime(2026, 12, 14, 12, 0, tzinfo=TASHKENT)
    h = jobs["history"].trigger.get_next_fire_time(None, noon)
    assert (h.hour, h.minute) == (20, 5)
    morning = datetime(2026, 12, 15, 7, 50, tzinfo=TASHKENT)
    assert jobs["history"].trigger.get_next_fire_time(None, morning).hour == 20
    # yangiliklar: savdo kuni 10:00:30 dan keyin — keyingi daqiqa; shanba — 10 daqiqada bir
    mon = datetime(2026, 12, 14, 10, 0, 30, tzinfo=TASHKENT)
    assert jobs["news"].trigger.get_next_fire_time(None, mon).minute == 1
    sat_news = datetime(2026, 12, 19, 10, 1, tzinfo=TASHKENT)
    assert jobs["news"].trigger.get_next_fire_time(None, sat_news).minute == 10
    sat = datetime(2026, 12, 19, 9, 0, tzinfo=TASHKENT)  # shanba
    nxt = jobs["intraday"].trigger.get_next_fire_time(None, sat)
    assert nxt.weekday() == 0 and (nxt.hour, nxt.minute) == (10, 0)
    ev = jobs["evening"].trigger.get_next_fire_time(None, sat)
    assert (ev.weekday(), ev.hour, ev.minute) == (0, 17, 15)
    assert sched.state == 0  # ishga tushirilmagan
