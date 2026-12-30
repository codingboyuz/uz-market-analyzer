"""openinfo.uz manbalari (rasmiy API, HTML skreping yo'q).

* faktlar: bosqich-2 dagi `refresh_recent_disclosures` (1–2 so'rov) → `facts` jadvali → yangilik sifatida.
* UZSE yangiliklari / tahlil: birinchi sahifa (eng yangilari birinchi), 20 ta yozuv — 1 so'rov.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import select

from uzma.models.db import Fact
from uzma.news.sources import RawItem
from uzma.news.text import detect_lang, snippet, strip_html

TASHKENT_OFFSET = timedelta(hours=5)  # O'zbekistonda yozgi vaqt yo'q


def _local_to_utc(v: str | datetime | None) -> datetime | None:
    if not v:
        return None
    if isinstance(v, str):
        try:
            v = datetime.fromisoformat(v.replace(" ", "T")[:19])
        except ValueError:
            return None
    return v - TASHKENT_OFFSET


def facts_since(sf, client, since_local: datetime) -> list[RawItem]:
    from uzma.ingest.fundamentals import refresh_recent_disclosures

    refresh_recent_disclosures(sf, client, since_local)
    with sf() as s:
        rows = s.execute(select(Fact).where(Fact.pub_date >= since_local)).scalars().all()
        out = []
        for f in rows:
            title = (f.short_title or f.title or f"Muhim fakt №{f.fact_number}").strip()
            text = f.title if f.title and f.title != title else ""
            out.append(RawItem(f"fact:{f.id}", title, snippet(text), f.link, _local_to_utc(f.pub_date),
                               "uz", fact_number=f.fact_number, organization_id=f.organization_id))
    return out


def uzse_feed(client, path: str, page_size: int = 20) -> list[RawItem]:
    data = client.get_json(path, {"page_size": page_size})
    out = []
    kind = "news" if "news" in path else "analytics"
    for r in data.get("results", []):
        title = (r.get("title_uz") or r.get("title") or r.get("title_en") or "").strip()
        if not title:
            continue
        body = r.get("content_uz") or r.get("content") or r.get("content_en") or ""
        lang = r.get("locale") or detect_lang(title)
        out.append(RawItem(f"{kind}:{r['id']}", title, snippet(strip_html(body)), None,
                           _local_to_utc(r.get("created_at")), lang))
    return out
