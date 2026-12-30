"""`uzma worker`: rejalashtiruvchi (APScheduler, Toshkent vaqti).

Barcha ishlar BITTA oqimda ketma-ket bajariladi — openinfo'ga bir vaqtda faqat bitta so'rov.
* Savdo vaqti (du–ju, 10:00–16:59), har 15 daqiqada: bugungi savdolar + yangi faktlar/dividendlar
  + ogohlantirishlar.
* Savdodan tashqari (har kuni 08–09, 17–22), har 30 daqiqada: yangi faktlar + ogohlantirishlar.
* Ish kunlari 17:15: to'liq yangilash (oxirgi kunlar, qog'ozlar ro'yxati, valyuta) + kunlik hisobot.
* Har kuni 21:00: to'liq yangilash (dam olish kunlari ham — "ma'lumot eskirdi" tekshiruvi uchun).
* Yakshanba 22:00: fundamental ma'lumotlar (hisobotlar, dividendlar, aksiyalar soni).
* Har kecha 20:00–07:59, har 20 daqiqada: tarixni to'ldirish (eng yangi yetishmagan kunlardan,
  bir ishda ko'pi bilan `backfill_days_per_run` kun — boshqa ishlarni uzoq to'smaydi).
* Shanba 08:30: dollar kursi tarixi + ML tajriba (walk-forward) — hisobot `data/ml/report.json`.
"""

from __future__ import annotations

import logging
import threading
from datetime import timedelta

from apscheduler.executors.pool import ThreadPoolExecutor
from apscheduler.schedulers.blocking import BlockingScheduler
from apscheduler.triggers.combining import OrTrigger
from apscheduler.triggers.cron import CronTrigger

from uzma.alerts.service import now_tashkent, run_alerts, send_daily_summary
from uzma.alerts.telegram import TelegramClient
from uzma.clients.openinfo import OpenInfoClient
from uzma.config import TASHKENT, Settings
from uzma.ingest import fundamentals, reference, trades

log = logging.getLogger(__name__)


class Jobs:
    def __init__(self, sf, tg: TelegramClient | None, settings: Settings):
        self.sf, self.tg, self.settings = sf, tg, settings

    def _alerts(self):
        if self.tg is not None:
            log.info("Ogohlantirishlar: %s", run_alerts(self.sf, self.tg, self.settings))

    def _disclosures(self, client):
        since = now_tashkent() - timedelta(days=2)
        log.info("Yangi faktlar: %s", fundamentals.refresh_recent_disclosures(self.sf, client, since))

    def intraday(self):
        quick = self.settings.model_copy(update={"update_lookback_days": 1})
        with OpenInfoClient(self.settings) as client:
            log.info("Savdo ichida yangilash: %s",
                     trades.update(self.sf, client, settings=quick, max_days=3))
            self._disclosures(client)
        self._alerts()

    def disclosures(self):
        with OpenInfoClient(self.settings) as client:
            self._disclosures(client)
        self._alerts()

    def _full_update(self):
        with OpenInfoClient(self.settings) as client:
            log.info("To'liq yangilash: %s", trades.update(self.sf, client, settings=self.settings))
            reference.refresh_securities(self.sf, client)
            self._disclosures(client)
        reference.refresh_fx(self.sf)

    def evening(self):
        self._full_update()
        self._alerts()
        if self.tg is not None:
            log.info("Kunlik hisobot: %s", send_daily_summary(self.sf, self.tg, self.settings))

    def nightly(self):
        self._full_update()
        self._alerts()

    def news(self):
        """Yangiliklar: yig'ish (har manba o'z intervalida) → tahlil → ogohlantirish.
        Kechasi 03:30 da yetarli yangi belgi bo'lsa ML qayta o'qitiladi (yomon bo'lsa almashtirilmaydi)."""
        from uzma.news.collector import collect
        from uzma.news.pipeline import NewsPipeline

        st = collect(self.sf, self.settings)
        if st["new"] or st["errors"]:
            log.info("Yangiliklar: yangi=%s xato=%s", st["new"], list(st["errors"]))
        if st["new"]:
            log.info("Tahlil: %s", NewsPipeline(self.sf, self.settings).process_pending().as_dict())
            self._alerts()

    def news_train(self):
        from uzma.news.service import train_model

        log.info("ML o'qitish: %s", train_model(self.sf, self.settings))

    def history(self):
        from datetime import date

        start = date.fromisoformat(self.settings.history_start)
        with OpenInfoClient(self.settings) as client:
            st = trades.backfill(self.sf, client, start, settings=self.settings,
                                 respect_window=True, newest_first=True,
                                 max_days=self.settings.backfill_days_per_run)
        if st["days"] or st["errors"]:
            log.info("Tarix: %s", st)

    def ml(self):
        from datetime import date

        from uzma.ml.experiment import run_experiment

        log.info("Kurs tarixi: %s", reference.backfill_fx(
            self.sf, date.fromisoformat(self.settings.history_start)))
        rep = run_experiment(self.sf, self.settings)
        log.info("ML tajriba: %s", rep["status"])

    def weekly_fundamentals(self):
        with OpenInfoClient(self.settings) as client:
            log.info("Fundamental: %s",
                     fundamentals.refresh_all(self.sf, client, self.settings, skip_facts=True))


def _safe(fn):
    def run():
        try:
            fn()
        except Exception:  # noqa: BLE001 — bitta ish yiqilsa, rejalashtiruvchi to'xtamaydi
            log.exception("Ish xato bilan tugadi: %s", fn.__name__)
    run.__name__ = fn.__name__
    return run


def build_scheduler(jobs: Jobs, settings: Settings) -> BlockingScheduler:
    sched = BlockingScheduler(
        timezone=TASHKENT,
        executors={"default": ThreadPoolExecutor(1)},  # bitta oqim = bitta so'rov
        job_defaults={"coalesce": True, "max_instances": 1, "misfire_grace_time": 600},
    )
    s, e = settings.trading_start_hour, settings.trading_end_hour - 1
    hh, mm = (int(x) for x in settings.daily_summary_time.split(":"))
    every = settings.intraday_interval_minutes
    plan = [
        (jobs.intraday, CronTrigger(day_of_week="mon-fri", hour=f"{s}-{e}", minute=f"*/{every}",
                                    timezone=TASHKENT)),
        (jobs.disclosures, CronTrigger(hour=f"8-{s - 1},{e + 1}-22", minute="*/30", timezone=TASHKENT)),
        (jobs.evening, CronTrigger(day_of_week="mon-fri", hour=hh, minute=mm, timezone=TASHKENT)),
        (jobs.nightly, CronTrigger(hour=21, minute=0, timezone=TASHKENT)),
        (jobs.weekly_fundamentals, CronTrigger(day_of_week="sun", hour=22, minute=0, timezone=TASHKENT)),
    ]
    ws, we = settings.backfill_window_start_hour, settings.backfill_window_end_hour - 1
    plan.append((jobs.history, CronTrigger(hour=f"{ws}-23,0-{we}", minute="5,25,45",
                                           timezone=TASHKENT)))
    plan.append((jobs.ml, CronTrigger(day_of_week="sat", hour=8, minute=30, timezone=TASHKENT)))
    if settings.news_enabled:
        # savdo kunlari 09–17:59 har daqiqa (faktlar 1 daq), qolgan vaqtda har 10 daqiqa
        plan.append((jobs.news, OrTrigger([
            CronTrigger(day_of_week="mon-fri", hour="9-17", minute="*", timezone=TASHKENT),
            CronTrigger(day_of_week="mon-fri", hour="0-8,18-23", minute="*/10", timezone=TASHKENT),
            CronTrigger(day_of_week="sat,sun", minute="*/10", timezone=TASHKENT)])))
        plan.append((jobs.news_train, CronTrigger(hour=3, minute=30, timezone=TASHKENT)))
    for fn, trigger in plan:
        job_id = "fundamentals" if fn.__name__ == "weekly_fundamentals" else fn.__name__
        sched.add_job(_safe(fn), trigger, id=job_id, name=job_id)
    return sched


def run_worker(sf, settings: Settings, tg: TelegramClient | None, with_bot: bool = False) -> None:
    logging.getLogger("apscheduler.scheduler").setLevel(logging.WARNING)
    jobs = Jobs(sf, tg, settings)
    sched = build_scheduler(jobs, settings)
    stop = threading.Event()
    if with_bot and tg is not None:
        from uzma.alerts.bot import run_bot
        threading.Thread(target=run_bot, args=(sf, tg, settings, stop), daemon=True,
                         name="bot").start()
    for job in sched.get_jobs():
        log.info("Ish: %-13s keyingi: %s", job.id, job.trigger.get_next_fire_time(None, _now()))
    try:
        sched.start()
    finally:
        stop.set()


def _now():
    from datetime import datetime
    return datetime.now(TASHKENT)
