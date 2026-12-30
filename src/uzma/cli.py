"""`uzma` buyruqlari.

  uzma init-db                       — bazani yaratish/migratsiya
  uzma backfill --from 2023-01-01    — tarixiy yuklash (faqat 20:00–08:00 Toshkent)
  uzma update                        — oxirgi kunlarni yangilash + qog'ozlar ro'yxati + valyuta
  uzma top [-n 20]                   — eng likvid aksiyalar
  uzma report [--date YYYY-MM-DD]    — Excel hisobot (reports/market_YYYY-MM-DD.xlsx)
  uzma status                        — oxirgi yuklashlar holati
  uzma rebuild-bars                  — kunlik bar'larni bazadagi savdolardan qayta qurish
  uzma api                           — dashboard uchun FastAPI (127.0.0.1:8000)
  uzma fundamentals [--no-facts]     — hisobotlar, dividendlar, faktlar, aksiyalar soni
  uzma screen -f "dy>10%" -f "liq>50000000"  — fundamental + bozor filtrlari
  uzma alerts [--dry-run]            — ogohlantirishlarni bir marta tekshirish va yuborish
  uzma summary [--dry-run] [--chat ID] — kunlik hisobotni yuborish
  uzma bot [--simulate "/stock HMKB" --chat ID] — Telegram bot (long polling)
  uzma worker [--with-bot]           — rejalashtiruvchi (yangilash + ogohlantirish + hisobot)
  uzma news collect|process|train|…  — yangiliklar agenti (4.5-bosqich)
  uzma fx-history [--from 2023-01-01] — Markaziy bank dollar kursi tarixi (haftalik)
  uzma ml [--horizons 5 20]          — ML tajriba: walk-forward, baseline'lar, hisobot
  uzma copy-db --to URL [--from URL] — bazani to'liq ko'chirish (SQLite -> PostgreSQL)
"""

from __future__ import annotations

import argparse
import json
import logging
import sys
from datetime import date, timedelta

import pandas as pd
from sqlalchemy import func, select

from uzma.analytics.market import compute_metrics, top_liquid
from uzma.analytics.screener import FILTER_ALIASES, FilterError, apply_filters
from uzma.clients.openinfo import OpenInfoClient
from uzma.config import get_settings
from uzma.database import make_engine, make_session_factory, upgrade_db
from uzma.ingest import fundamentals, reference, trades
from uzma.logging_setup import setup_logging
from uzma.models.db import IngestRun, Security
from uzma.reports.excel import write_report
from uzma.service import add_fundamentals

log = logging.getLogger("uzma")
SMALL_RANGE_DAYS = 7  # bundan kichik yuklash "katta backfill" hisoblanmaydi


def _sf():
    engine = make_engine()
    upgrade_db(engine)
    return make_session_factory(engine)


def _securities_df(session) -> pd.DataFrame:
    rows = session.execute(select(Security.isin, Security.ticker, Security.short_name,
                                  Security.stock_type, Security.market_id)).all()
    return pd.DataFrame(rows, columns=["isin", "ticker", "short_name", "stock_type", "market_id"])


def _metrics(sf, as_of: date | None):
    with sf() as session:
        start = (as_of or date.today()) - timedelta(days=800)  # SMA200 + 1 yil uchun yetarli
        bars = trades.load_bars(session, start)
        secs = _securities_df(session)
    if bars.empty:
        return None, secs, None
    if as_of is None:
        as_of = bars.loc[bars["traded"], "date"].max().date()
    stk = set(secs.loc[secs["market_id"] == "STK", "isin"])
    metrics = compute_metrics(bars[bars["isin"].isin(stk)], as_of)
    with sf() as session:
        metrics = add_fundamentals(session, metrics, as_of)
    return metrics, secs, as_of


def cmd_init_db(args) -> int:
    _sf()
    print("Baza tayyor:", get_settings().database_url)
    return 0


def cmd_backfill(args) -> int:
    settings = get_settings()
    start = date.fromisoformat(args.from_date)
    end = date.fromisoformat(args.to_date) if args.to_date else None
    span = ((end or date.today()) - start).days + 1
    sf = _sf()
    with OpenInfoClient(settings) as client:
        stats = trades.backfill(sf, client, start, end, market=args.market, settings=settings,
                                respect_window=span > SMALL_RANGE_DAYS)
        stats["requests"] = client.request_count
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 1 if stats["errors"] else 0


def cmd_update(args) -> int:
    settings = get_settings()
    sf = _sf()
    with OpenInfoClient(settings) as client:
        stats = trades.update(sf, client, market=args.market, settings=settings)
        if not args.no_reference:
            try:
                stats["securities_listed"] = reference.refresh_securities(sf, client)
            except Exception as e:  # noqa: BLE001
                log.warning("Qog'ozlar ro'yxati yangilanmadi: %r", e)
                stats["errors"] += 1
            stats["fx_rates"] = reference.refresh_fx(sf)
        stats["requests"] = client.request_count
    print(json.dumps(stats, ensure_ascii=False, indent=2))
    return 1 if stats["errors"] else 0


def _fmt_top(top: pd.DataFrame, secs: pd.DataFrame) -> str:
    df = top.merge(secs, on="isin", how="left")
    lines = [f"{'№':>2}  {'Ticker':<7} {'Oxirgi narx':>13} {'1 kun':>7} {'1 oy':>7} "
             f"{'O`rt. kunlik savdo, so`m':>25} {'Savdo kunlari':>13}  Kompaniya"]
    for i, r in df.iterrows():
        def p(x):
            if pd.isna(x):
                return "   —  "
            return "  0.0%" if round(x * 100, 1) == 0 else f"{x * 100:+6.1f}%"
        lines.append(
            f"{i + 1:>2}  {str(r.ticker or ''):<7} {r.last_close:>13,.2f} {p(r.chg_1d):>7} "
            f"{p(r.chg_1m):>7} {r.avg_daily_value_30:>25,.0f} {r.traded_share_30:>12.0%}  "
            f"{(r.short_name or '')[:40]}"
        )
    return "\n".join(lines)


def cmd_top(args) -> int:
    metrics, secs, as_of = _metrics(_sf(), None)
    if metrics is None:
        print("Bazada ma'lumot yo'q. Avval `uzma backfill` yoki `uzma update` ni ishga tushiring.")
        return 1
    print(f"Eng likvid {args.n} ta aksiya — ma'lumot sanasi {as_of}. Manba: openinfo.uz\n")
    print(_fmt_top(top_liquid(metrics, args.n), secs))
    print("\nBu investitsiya maslahati emas — faqat ma'lumot.")
    return 0


def cmd_report(args) -> int:
    settings = get_settings()
    as_of = date.fromisoformat(args.date) if args.date else None
    metrics, secs, as_of = _metrics(_sf(), as_of)
    if metrics is None or metrics.empty:
        print("Bazada ma'lumot yo'q. Avval `uzma backfill` yoki `uzma update` ni ishga tushiring.")
        return 1
    macro = (f"Solishtirish uchun: Markaziy bank asosiy stavkasi {settings.cbu_policy_rate:.1%} "
             f"({settings.cbu_policy_rate_date} holatiga, qo'lda kiritilgan)."
             if settings.cbu_policy_rate is not None else "")
    path = write_report(metrics, secs, top_liquid(metrics, 20), as_of, settings.reports_dir, macro)
    print(f"Hisobot: {path}  ({len(metrics)} ta aksiya, ma'lumot sanasi {as_of})")
    return 0


def cmd_status(args) -> int:
    sf = _sf()
    with sf() as session:
        rows = session.execute(
            select(IngestRun.endpoint, IngestRun.status, func.count(), func.max(IngestRun.finished_at),
                   func.min(IngestRun.target_date), func.max(IngestRun.target_date))
            .group_by(IngestRun.endpoint, IngestRun.status)
        ).all()
        errors = session.execute(
            select(IngestRun.target_date, IngestRun.error).where(IngestRun.status == "error")
            .order_by(IngestRun.id.desc()).limit(5)
        ).all()
    for ep, st, n, last, dmin, dmax in rows:
        print(f"{ep:<24} {st:<6} {n:>6} ta  oxirgi: {last}  sanalar: {dmin}..{dmax}")
    for d, err in errors:
        print(f"  xato {d}: {err[:150]}")
    return 0


def cmd_rebuild_bars(args) -> int:
    sf = _sf()
    start = date.fromisoformat(args.from_date) if args.from_date else date(2000, 1, 1)
    with sf.begin() as session:
        n = trades.rebuild_bars(session, args.market, start, date.today())
    print(f"Qayta qurildi: {n} ta kunlik bar (faqat asosiy savdo rejimi: "
          f"{', '.join(sorted(trades.PRICE_BOARDS))})")
    return 0


def cmd_api(args) -> int:
    import uvicorn

    uvicorn.run("uzma.api.main:app", host=args.host, port=args.port, log_level="info")
    return 0


def cmd_fundamentals(args) -> int:
    sf = _sf()
    with OpenInfoClient() as client:
        out = fundamentals.refresh_all(sf, client, skip_facts=args.no_facts)
    print(json.dumps(out, ensure_ascii=False, default=str, indent=1))
    return 0


def _p(v, pct=False) -> str:
    if v is None or pd.isna(v):
        return "—"
    return f"{v * 100:.1f}%" if pct else f"{v:,.1f}"


def cmd_screen(args) -> int:
    metrics, secs, as_of = _metrics(_sf(), None)
    if metrics is None or metrics.empty:
        print("Bazada ma'lumot yo'q.")
        return 1
    try:
        res = apply_filters(metrics, args.filter)
    except FilterError as e:
        print(e)
        print("Qisqa nomlar: " + ", ".join(f"{k}={v}" for k, v in FILTER_ALIASES.items()))
        return 2
    res = res.merge(secs[["isin", "ticker"]], on="isin", how="left").sort_values(
        "avg_daily_value_30", ascending=False)
    s = get_settings()
    print(f"Ma'lumot sanasi {as_of}. Filtrlar: {args.filter or '(yo`q)'} -> {len(res)} ta aksiya. "
          f"MB asosiy stavkasi: {_p(s.cbu_policy_rate, True)}")
    print(f"{'Tiker':8} {'Narx':>10} {'Div.daromad':>11} {'P/E':>7} {'P/B':>7} {'ROE':>7} "
          f"{'Kun.hajm(mln)':>14} {'Savdo kun':>9}  Izoh")
    for r in res.head(args.n).itertuples():
        print(f"{r.ticker or r.isin:8} {r.last_close:>10,.2f} {_p(r.dividend_yield, True):>11} "
              f"{_p(r.pe):>7} {_p(r.pb):>7} {_p(r.roe, True):>7} "
              f"{(r.avg_daily_value_30 or 0) / 1e6:>14,.1f} {_p(r.traded_share_30, True):>9}  "
              f"{'! ' + r.fund_flags if isinstance(r.fund_flags, str) and r.fund_flags else ''}")
    print("Bu tavsiya emas: faqat siz bergan shartlar bo'yicha saralash. Manba: openinfo.uz")
    return 0


def _telegram(settings, dry_run: bool):
    from uzma.alerts.telegram import TelegramClient, TelegramError

    try:
        return TelegramClient(settings.telegram_bot_token, settings.telegram_api_url, dry_run=dry_run)
    except TelegramError as e:
        print(f"{e}. Sinov uchun --dry-run qo'shing.")
        return None


def cmd_alerts(args) -> int:
    from uzma.alerts.service import run_alerts

    settings = get_settings()
    tg = _telegram(settings, args.dry_run)
    if tg is None:
        return 2
    with tg:
        print(json.dumps(run_alerts(_sf(), tg, settings), ensure_ascii=False))
    return 0


def cmd_summary(args) -> int:
    from uzma.alerts.service import send_daily_summary

    settings = get_settings()
    tg = _telegram(settings, args.dry_run)
    if tg is None:
        return 2
    chats = [args.chat] if args.chat is not None else None
    if chats is None and args.dry_run and not settings.allowed_chat_ids:
        chats = [0]
    with tg:
        print(json.dumps(send_daily_summary(_sf(), tg, settings, force=True, chats=chats),
                         ensure_ascii=False))
    return 0


def cmd_bot(args) -> int:
    from uzma.alerts.bot import handle, run_bot

    settings = get_settings()
    sf = _sf()
    if args.simulate:  # Telegram'siz sinov: buyruq javobini terminalga chiqaradi
        for text in args.simulate:
            print(f">>> {text}\n{handle(sf, settings, args.chat, text)}\n")
        return 0
    tg = _telegram(settings, False)
    if tg is None:
        return 2
    with tg:
        run_bot(sf, tg, settings)
    return 0


def cmd_worker(args) -> int:
    from uzma.scheduler import run_worker

    settings = get_settings()
    tg = None
    if settings.telegram_bot_token:
        tg = _telegram(settings, False)
    elif args.dry_run:
        tg = _telegram(settings, True)
    else:
        log.warning("Telegram tokeni yo'q: faqat ma'lumot yangilanadi, xabar yuborilmaydi")
    run_worker(_sf(), settings, tg, with_bot=args.with_bot)
    return 0


def cmd_news(args) -> int:
    from uzma.news import service as ns

    settings = get_settings()
    sf = _sf()
    act = args.action
    if act == "collect":
        from uzma.news.collector import collect

        res = collect(sf, settings, only=args.only, force=args.force)
        print(json.dumps(res, ensure_ascii=False, indent=1))
    if act in ("collect", "process"):
        from uzma.news.pipeline import NewsPipeline

        st = NewsPipeline(sf, settings, use_llm=not args.no_llm).process_pending(reprocess=args.reprocess)
        print(json.dumps({"process": st.as_dict()}, ensure_ascii=False))
    elif act == "train":
        print(json.dumps(ns.train_model(sf, settings, force=args.force), ensure_ascii=False, indent=1))
    elif act == "sources":
        for x in ns.source_status(sf):
            state = "yoniq" if x["active"] else f"O'CHIQ ({x['disabled_reason']})"
            print(f"{x['key']:<20} {state:<10} yozuvlar={x['items']:<5} xato={x['errors']} "
                  f"LLM={'ha' if x['allow_llm'] else "yo'q"} oxirgi={x['last_success_at']}")
    elif act == "source":
        if not args.key or args.enable == args.disable:
            print("Foydalanish: uzma news source <key> --enable | --disable")
            return 2
        ok = ns.set_source_active(sf, args.key, args.enable)
        print("OK" if ok else "Manba topilmadi")
        return 0 if ok else 1
    elif act == "alias":
        if not args.key or not args.isin:
            print("Foydalanish: uzma news alias \"Nom\" --isin UZ...")
            return 2
        from uzma.models.db import EntityAlias
        with sf.begin() as s:
            s.add(EntityAlias(alias=args.key, isin=args.isin, note="qo'lda"))
        print("OK")
    elif act == "list":
        rows = ns.list_news(sf, isin=args.isin, relevant=None if args.all else True, limit=args.limit)
        for it in rows["items"]:
            a = it["analysis"]
            comp = ",".join(c["ticker"] for c in it["companies"]) or "-"
            print(f"{it['published_at'][:16]} [{it['source']['key']}] {a['category']}/{a['impact']}/"
                  f"{a['importance']} {round(a['confidence'] * 100)}% {comp} :: {it['title'][:90]}")
    return 0


def cmd_fx_history(args) -> int:
    settings = get_settings()
    start = date.fromisoformat(args.from_date or settings.history_start)
    st = reference.backfill_fx(_sf(), start)
    print(json.dumps(st, ensure_ascii=False))
    return 0


def cmd_ml(args) -> int:
    from uzma.ml.experiment import run_experiment

    settings = get_settings()
    rep = run_experiment(_sf(), settings, horizons=args.horizons)
    if rep["status"] != "ok":
        print(rep.get("message"))
        return 0
    for h, hr in rep["horizons"].items():
        if hr.get("status") != "ok":
            print(f"{h} sessiya: ma'lumot yetarli emas")
            continue
        c, st, v = hr["classification"], hr["strategy"]["stats"], hr["verdict"]
        print(f"\n=== {h} sessiya: test {hr['test_from']}..{hr['test_to']} ({hr['test_months']} oy, "
              f"{c['rows']} qator, oshganlar ulushi {c['base_rate']:.0%}) ===")
        print(f"{'':32}{'aniqlik':>9}{'ROC-AUC':>9}{'jami':>10}{'max DD':>9}")
        strat_of = {"logreg": "model" if v["best_model"] == "logreg" else None,
                    "hgb": "model" if v["best_model"] == "hgb" else None,
                    "momentum": "momentum", "random": "random", "always_up": "buyhold"}
        for k, sk in strat_of.items():
            m = c[k]
            s_ = st.get(sk, {}) if sk else {}
            tr, dd = s_.get("total_return"), s_.get("max_drawdown")
            print(f"{rep['models'][k]:32}{(m['accuracy'] or 0):>9.3f}{(m['auc'] or 0):>9.3f}"
                  f"{'' if tr is None else f'{tr:+.1%}':>10}{'' if dd is None else f'{dd:.1%}':>9}")
        print("Hukm:", v["text"])
        vol = hr.get("volatility")
        if vol:
            print(f"Volatillik: MAE model {vol['mae_model']} vs baseline {vol['mae_baseline']}")
    print(f"\nHisobot: {settings.ml_dir}/report.json ({rep['runtime_seconds']} s)")
    return 0


def cmd_copy_db(args) -> int:
    from uzma.copydb import check_lengths, copy_database

    src = args.src or get_settings().database_url
    if args.check:
        problems = check_lengths(make_engine(src))
        print("\n".join(problems) if problems else "Muammo yo'q: barcha qiymatlar ustun uzunligiga sig'adi.")
        return 1 if problems else 0
    if not args.dst:
        print("--to kerak (masalan postgresql+psycopg://uzma:PAROL@localhost:5432/uzma)")
        return 2
    try:
        counts = copy_database(src, args.dst)
    except ValueError as e:
        print(f"To'xtatildi: {e}")
        return 1
    print(f"Tayyor: {sum(counts.values()):,} qator, {len(counts)} jadval.")
    return 0


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="uzma", description="UZ Market Analyzer")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init-db", help="bazani yaratish").set_defaults(func=cmd_init_db)

    b = sub.add_parser("backfill", help="tarixiy savdolarni yuklash")
    b.add_argument("--from", dest="from_date", required=True)
    b.add_argument("--to", dest="to_date")
    b.add_argument("--market", default="STK")
    b.set_defaults(func=cmd_backfill)

    u = sub.add_parser("update", help="oxirgi kunlarni yangilash")
    u.add_argument("--market", default="STK")
    u.add_argument("--no-reference", action="store_true", help="screener va valyutani o'tkazish")
    u.set_defaults(func=cmd_update)

    t = sub.add_parser("top", help="eng likvid aksiyalar")
    t.add_argument("-n", type=int, default=20)
    t.set_defaults(func=cmd_top)

    r = sub.add_parser("report", help="Excel hisobot")
    r.add_argument("--date")
    r.set_defaults(func=cmd_report)

    sub.add_parser("status", help="yuklashlar holati").set_defaults(func=cmd_status)

    rb = sub.add_parser("rebuild-bars", help="kunlik bar'larni bazadagi savdolardan qayta qurish")
    rb.add_argument("--from", dest="from_date")
    rb.add_argument("--market", default="STK")
    rb.set_defaults(func=cmd_rebuild_bars)

    fu = sub.add_parser("fundamentals", help="hisobotlar, dividendlar, faktlar (openinfo)")
    fu.add_argument("--no-facts", action="store_true")
    fu.set_defaults(func=cmd_fundamentals)

    sc = sub.add_parser("screen", help="filtrlar bo'yicha saralash (masalan: -f 'dy>10%%')")
    sc.add_argument("-f", "--filter", action="append", default=[])
    sc.add_argument("-n", type=int, default=30)
    sc.set_defaults(func=cmd_screen)

    al = sub.add_parser("alerts", help="ogohlantirishlarni bir marta tekshirish va yuborish")
    al.add_argument("--dry-run", action="store_true", help="Telegram'ga yubormay, terminalga chiqarish")
    al.set_defaults(func=cmd_alerts)

    sm = sub.add_parser("summary", help="kunlik hisobotni hozir yuborish")
    sm.add_argument("--dry-run", action="store_true")
    sm.add_argument("--chat", type=int)
    sm.set_defaults(func=cmd_summary)

    bt = sub.add_parser("bot", help="Telegram bot (faqat ruxsat etilgan chat_id'lar)")
    bt.add_argument("--simulate", action="append", help="buyruqni Telegram'siz sinash")
    bt.add_argument("--chat", type=int, default=0)
    bt.set_defaults(func=cmd_bot)

    wk = sub.add_parser("worker", help="rejalashtiruvchi: yangilash, ogohlantirish, kunlik hisobot")
    wk.add_argument("--with-bot", action="store_true", help="botni ham shu jarayonda ishga tushirish")
    wk.add_argument("--dry-run", action="store_true", help="tokensiz: xabarlarni terminalga chiqarish")
    wk.set_defaults(func=cmd_worker)

    nw = sub.add_parser("news", help="yangiliklar agenti: collect|process|train|sources|source|alias|list")
    nw.add_argument("action", choices=["collect", "process", "train", "sources", "source", "alias", "list"])
    nw.add_argument("key", nargs="?", help="manba kaliti (source) yoki nom (alias)")
    nw.add_argument("--only", nargs="*", help="faqat shu manbalar (collect)")
    nw.add_argument("--force", action="store_true", help="intervalga qaramay (collect) / majburiy (train)")
    nw.add_argument("--reprocess", action="store_true", help="avval tahlil qilinganlarni ham qayta")
    nw.add_argument("--no-llm", action="store_true", help="LLM qatlamisiz")
    nw.add_argument("--enable", action="store_true")
    nw.add_argument("--disable", action="store_true")
    nw.add_argument("--isin")
    nw.add_argument("--all", action="store_true", help="aloqasizlarini ham ko'rsatish (list)")
    nw.add_argument("--limit", type=int, default=30)
    nw.set_defaults(func=cmd_news)

    fx = sub.add_parser("fx-history", help="Markaziy bank dollar kursi tarixi (haftalik, 1 so'rov/s)")
    fx.add_argument("--from", dest="from_date", default=None)
    fx.set_defaults(func=cmd_fx_history)

    ml = sub.add_parser("ml", help="ML tajriba (5-bosqich): walk-forward va baseline'lar")
    ml.add_argument("--horizons", nargs="*", type=int, help="savdo sessiyalari (default 5 20)")
    ml.set_defaults(func=cmd_ml)

    cp = sub.add_parser("copy-db", help="bazani boshqa bazaga to'liq ko'chirish (SQLite -> PostgreSQL)")
    cp.add_argument("--from", dest="src", help="manba URL (default: UZMA_DATABASE_URL)")
    cp.add_argument("--to", dest="dst", help="maqsad URL (bo'sh baza)")
    cp.add_argument("--check", action="store_true", help="faqat tekshirish: sig'maydigan qiymatlar")
    cp.set_defaults(func=cmd_copy_db)

    a = sub.add_parser("api", help="FastAPI serverini ishga tushirish (dashboard uchun)")
    a.add_argument("--host", default="127.0.0.1")
    a.add_argument("--port", type=int, default=8000)
    a.set_defaults(func=cmd_api)
    return p


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    s = get_settings()
    setup_logging(s.log_level, s.log_json)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
