"""Fundamental ma'lumotlarni yuklash: tashkilotlar, aksiyalar soni, yillik hisobotlar,
dividendlar va muhim faktlar. Faqat bazadagi savdo qilinadigan aksiyalar emitentlari uchun.

So'rovlar soni (taxminan, ~70 emitent): market-screener 1 + organizations 1–2 +
hisobotlar ro'yxati ~70 + yangi hisobot detallari (birinchi marta ~200, keyin faqat yangilari) +
dividendlar ~5 + faktlar ~70. Fair use limitlari doirasida (biz ≤ 60/min, bitta oqim).
"""

from __future__ import annotations

import logging
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from uzma.clients.openinfo import OpenInfoClient
from uzma.config import Settings, get_settings
from uzma.database import utcnow
from uzma.ingest.reports_parse import UNIT, parse_report
from uzma.models.db import (
    Dividend,
    Fact,
    Financial,
    IngestRun,
    MarketKpi,
    Organization,
    Security,
)
from uzma.models.schemas import to_decimal

log = logging.getLogger(__name__)
ORG_KIND = {1: "jsc", 5: "bank", 6: "insurance"}
COMMON = "01"  # stock-screener stock_type: 01 oddiy, 02 imtiyozli (tekshirilgan)
SHARES_TOLERANCE = Decimal("0.005")  # market_cap/narx butun songa shu qadar yaqin bo'lsa "aniq"


def _dec(v: Any) -> Decimal | None:
    try:
        return to_decimal(v)
    except ValueError:
        return None


def _date(v: Any) -> date | None:
    if not v:
        return None
    try:
        return date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def _dt(v: Any) -> datetime | None:
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace(" ", "T")[:19])
    except ValueError:
        return None


def _run(sf, endpoint: str, started: datetime, records: int, requests: int, error: str | None = None):
    with sf.begin() as s:
        s.add(IngestRun(kind="fundamentals", endpoint=endpoint, started_at=started,
                        finished_at=utcnow(), status="error" if error else "ok", records=records,
                        requests=requests, error=error))


# --- 1. market-screener: ISIN -> tashkilot, aksiyalar soni, manba KPI'lari ----------------
def derive_shares(market_cap: Decimal | None, price: Decimal | None) -> tuple[Decimal | None, str]:
    """market_cap = narx x aksiyalar soni. Nisbat butun songa yaqin bo'lsa ishonchli."""
    if not market_cap or not price or price <= 0:
        return None, "yo'q"
    ratio = market_cap / price
    rounded = ratio.quantize(Decimal(1))
    if rounded > 0 and abs(ratio - rounded) / rounded < SHARES_TOLERANCE:
        return rounded, "jami aksiyalar = market_cap / oddiy aksiya narxi"
    return rounded, "jami aksiyalar ≈ market_cap / oddiy aksiya narxi (taxminiy)"


def _pct(kpi: dict, key: str) -> Decimal | None:
    v = _dec(kpi.get(key)) if kpi.get(key) not in ("-", None) else None
    return None if v is None else v / 100


def refresh_market_kpis(sf: sessionmaker[Session], client: OpenInfoClient) -> int:
    started, req0 = utcnow(), client.request_count
    data = client.get_json("organizations/market-screener/")
    rows = data.get("results", []) if isinstance(data, dict) else data
    prices_rows, _ = client.stock_screener()
    prices = {r.get("isin_code"): _dec(r.get("trade_price")) for r in prices_rows}
    n = 0
    with sf.begin() as s:
        for r in rows:
            isin = r.get("isu_cd")
            if not isin:
                continue
            kpi = r.get("advanced_kpis") or {}
            mcap = _dec(r.get("market_cap"))
            ttm = _dec(r.get("ttm_earnings"))
            eq = _dec(kpi.get("total_equity")) if kpi.get("total_equity") not in ("-", None) else None
            s.merge(MarketKpi(
                isin=isin, organization_id=r.get("id"), fetched_at=utcnow(), market_cap=mcap,
                # API ttm_earnings va total_equity ni hisobotlardagidek MING SO'MDA beradi
                ttm_earnings=ttm * UNIT if ttm is not None else None,
                ttm_cutoff=r.get("ttm_cutoff"),
                total_equity=eq * UNIT if eq is not None else None,
                roe=_pct(kpi, "return_on_equity"), roa=_pct(kpi, "return_on_assets"),
                debt_to_equity=None if kpi.get("debt_to_equity_ratio") in ("-", None)
                else _dec(kpi.get("debt_to_equity_ratio")),
            ))
            sec = s.get(Security, isin)
            if sec is not None:
                sec.organization_id = r.get("id")
                # Tekshirilgan: market_cap oddiy va imtiyozli qatorlarda BIR XIL — bu kompaniya
                # bo'yicha "oddiy aksiya narxi x jami aksiyalar". Shuning uchun jami aksiyalar sonini
                # faqat oddiy aksiya narxidan tiklaymiz; imtiyozli qatorda hisoblamaymiz.
                if sec.stock_type == COMMON:
                    shares, how = derive_shares(mcap, prices.get(isin))
                    sec.shares_outstanding, sec.shares_source = shares, how if shares else None
                else:
                    sec.shares_outstanding, sec.shares_source = None, None
            n += 1
    _run(sf, "organizations/market-screener", started, n, client.request_count - req0)
    return n


def linked_org_ids(sf: sessionmaker[Session]) -> list[int]:
    with sf() as s:
        return sorted({i for (i,) in s.execute(
            select(Security.organization_id).where(Security.organization_id.is_not(None)))})


# --- 2. tashkilotlar ------------------------------------------------------------------
def refresh_organizations(sf: sessionmaker[Session], client: OpenInfoClient, org_ids: list[int]) -> int:
    started, req0 = utcnow(), client.request_count
    wanted = set(org_ids)
    rows, _ = client.fetch_all("organizations/organizations/", {"is_listing": "true"}, page_size=500)
    n = 0
    with sf.begin() as s:
        for r in rows:
            if r.get("id") not in wanted:
                continue
            s.merge(Organization(
                id=r["id"], inn=str(r.get("inn") or "") or None,
                short_name=r.get("short_name_text"), full_name=r.get("full_name_text"),
                kind=ORG_KIND.get(r.get("name_suffix"), "other"),
                tickers=r.get("exchange_ticket_name"), sector_code=str(r.get("okonx") or "") or None,
                is_listing=r.get("is_listing"), web_site=r.get("web_site"), updated_at=utcnow()))
            n += 1
    _run(sf, "organizations/organizations", started, n, client.request_count - req0)
    return n


# --- 3. yillik hisobotlar ------------------------------------------------------------------
def refresh_financials(
    sf: sessionmaker[Session], client: OpenInfoClient, org_ids: list[int], years: int = 3
) -> dict:
    started, req0 = utcnow(), client.request_count
    stats = {"new": 0, "skipped_known": 0, "unsupported": 0, "errors": 0}
    with sf() as s:
        # object_id har bir shakl (jsc/bank) jadvalida alohida -> kalit (shakl, id)
        known = {(f, r) for (f, r) in s.execute(select(Financial.form, Financial.report_id))}
    for org_id in org_ids:
        try:
            data = client.get_json("reports/main/", {
                "organization_id": org_id, "report_type": "annual",
                "report_type_category": "nsbu", "page_size": max(5, years)})
        except Exception as e:  # noqa: BLE001
            log.warning("Hisobotlar ro'yxati (%s): %r", org_id, e)
            stats["errors"] += 1
            continue
        for row in (data.get("results") or [])[:years]:
            obj, org_type = row.get("object_id"), (row.get("properties") or {}).get("org_type")
            if (org_type, obj) in known:
                stats["skipped_known"] += 1
                continue
            if org_type not in ("jsc", "bank"):
                stats["unsupported"] += 1
                continue
            try:
                detail = client.get_json(f"reports/{org_type}/annual/{obj}/")
                rep = parse_report(org_type, detail)
            except Exception as e:  # noqa: BLE001
                log.warning("Hisobot %s/%s: %r", org_type, obj, e)
                stats["errors"] += 1
                continue
            if rep is None:
                stats["errors"] += 1
                continue
            with sf.begin() as s:
                existing = s.execute(select(Financial).where(
                    Financial.organization_id == org_id, Financial.period_end == rep.period_end,
                    Financial.period_type == "annual")).scalar_one_or_none()
                f = existing or Financial(organization_id=org_id, period_end=rep.period_end,
                                          period_type="annual")
                f.form, f.report_id, f.pub_date = rep.form, obj, _dt(row.get("pub_date"))
                for k in ("revenue", "net_profit", "prev_net_profit", "total_assets", "equity",
                          "liabilities", "charter_capital"):
                    setattr(f, k, getattr(rep, k))
                s.add(f)
            known.add((org_type, obj))
            stats["new"] += 1
    _run(sf, "reports/annual", started, stats["new"], client.request_count - req0,
         None if not stats["errors"] else f"{stats['errors']} ta xato")
    return stats


# --- 4. dividendlar -------------------------------------------------------------------------
def dividend_from_row(r: dict) -> Dividend | None:
    try:
        org_id = int(r.get("organization_id"))
    except (TypeError, ValueError):
        return None
    return Dividend(
        id=r["id"], organization_id=org_id, pub_date=_dt(r.get("pub_date")),
        decision_date=_date(r.get("decision_date")),
        common_amount=_dec(r.get("common_share_amount")),
        common_percent=_dec(r.get("common_share_percent")),
        common_start=_date(r.get("common_share_start_date")),
        common_end=_date(r.get("common_share_end_date")),
        pref_amount=_dec(r.get("priviliged_share_amount")),  # API'dagi imlo: priviliged
        pref_percent=_dec(r.get("priviliged_share_percent")),
        pref_start=_date(r.get("priviliged_share_start_date")),
        pref_end=_date(r.get("priviliged_share_end_date")),
        link=r.get("link"))


def refresh_dividends(sf: sessionmaker[Session], client: OpenInfoClient, since: date) -> int:
    started, req0 = utcnow(), client.request_count
    rows, _ = client.fetch_all("disclosure/dividend-calendar/",
                               {"pub_date__gte": since.isoformat()})
    n = 0
    with sf.begin() as s:
        for r in rows:
            d = dividend_from_row(r)
            if d is not None:
                s.merge(d)
                n += 1
    _run(sf, "disclosure/dividend-calendar", started, n, client.request_count - req0)
    return n


# --- 5. muhim faktlar ---------------------------------------------------------------------
def refresh_facts(
    sf: sessionmaker[Session], client: OpenInfoClient, org_ids: list[int], since: datetime
) -> int:
    started, req0 = utcnow(), client.request_count
    n = errors = 0
    for org_id in org_ids:
        try:
            rows, _ = client.fetch_all("disclosure/facts/", {
                "organization_id": org_id, "pub_date__gte": since.strftime("%Y-%m-%dT%H:%M:%S")})
        except Exception as e:  # noqa: BLE001
            log.warning("Faktlar (%s): %r", org_id, e)
            errors += 1
            continue
        with sf.begin() as s:
            for r in rows:
                num = r.get("fact_number")
                s.merge(Fact(
                    id=r["id"], object_id=r.get("object_id"), organization_id=org_id,
                    fact_number=int(num) if str(num).isdigit() else 0,
                    title=r.get("fact_title"), short_title=r.get("fact_short_title"),
                    pub_date=_dt(r.get("pub_date")),
                    link=(f"https://openinfo.uz/facts/{num}/{r.get('object_id')}"
                          if r.get("object_id") else None)))
                n += 1
    _run(sf, "disclosure/facts", started, n, client.request_count - req0,
         f"{errors} ta xato" if errors else None)
    return n


def refresh_all(sf: sessionmaker[Session], client: OpenInfoClient, settings: Settings | None = None,
                skip_facts: bool = False) -> dict:
    settings = settings or get_settings()
    out: dict = {"market_kpis": refresh_market_kpis(sf, client)}
    org_ids = linked_org_ids(sf)
    out["organizations"] = refresh_organizations(sf, client, org_ids)
    out["financials"] = refresh_financials(sf, client, org_ids, settings.fundamentals_years)
    today = datetime.now(UTC).date()
    out["dividends"] = refresh_dividends(sf, client, today - timedelta(days=3 * 365))
    if not skip_facts:
        out["facts"] = refresh_facts(sf, client, org_ids,
                                     datetime.combine(today - timedelta(days=365), datetime.min.time()))
    out["requests"] = client.request_count
    return out


# --- 6. yengil kuzatuv: barcha kompaniyalar bo'yicha yangi faktlar va dividendlar --------------
def refresh_recent_disclosures(
    sf: sessionmaker[Session], client: OpenInfoClient, since: datetime
) -> dict:
    """1–2 so'rov: `disclosure/facts/?pub_date__gte=` (tashkilot filtrisiz) + dividend-calendar.
    Faqat bazadagi qog'ozlar emitentlari saqlanadi. `since` — Toshkent vaqti (naive)."""
    started, req0 = utcnow(), client.request_count
    orgs = set(linked_org_ids(sf))
    rows, _ = client.fetch_all("disclosure/facts/",
                               {"pub_date__gte": since.strftime("%Y-%m-%dT%H:%M:%S")})
    n_facts = 0
    with sf.begin() as s:
        for r in rows:
            org = r.get("organization")
            if org not in orgs:
                continue
            num = r.get("fact_number")
            s.merge(Fact(
                id=r["id"], object_id=r.get("object_id"), organization_id=org,
                fact_number=int(num) if str(num).isdigit() else 0,
                title=r.get("fact_title"), short_title=r.get("fact_short_title"),
                pub_date=_dt(r.get("pub_date")),
                link=(f"https://openinfo.uz/facts/{num}/{r.get('object_id')}"
                      if r.get("object_id") else None)))
            n_facts += 1
    divs, _ = client.fetch_all("disclosure/dividend-calendar/",
                               {"pub_date__gte": since.date().isoformat()})
    n_divs = 0
    with sf.begin() as s:
        for r in divs:
            d = dividend_from_row(r)
            if d is not None and d.organization_id in orgs:
                s.merge(d)
                n_divs += 1
    _run(sf, "disclosure/recent", started, n_facts + n_divs, client.request_count - req0)
    return {"facts": n_facts, "dividends": n_divs}
