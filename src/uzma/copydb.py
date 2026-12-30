"""Bir bazadan boshqasiga to'liq nusxa (masalan, lokal SQLite -> serverdagi PostgreSQL).

Maqsad: serverda tarixni openinfo'dan qayta yuklamaslik (fair use). Tartib:
1) manbadagi qiymatlar maqsad ustun cheklovlariga (String uzunligi) sig'ishini tekshiradi;
2) maqsadda sxemani migratsiyalar bilan yaratadi va u bo'sh ekanini tekshiradi;
3) jadvallarni bog'liqlik tartibida bo'laklab ko'chiradi (bitta tranzaksiyada);
4) PostgreSQL'da avtomatik id ketma-ketliklarini (sequence) max(id) ga suradi.
"""

from __future__ import annotations

import logging
from collections.abc import Callable

from sqlalchemy import Engine, String, func, inspect, select, text

from uzma.database import make_engine, upgrade_db
from uzma.models.db import Base

log = logging.getLogger(__name__)

CHUNK = 5000


def check_lengths(src: Engine) -> list[str]:
    """Maqsad bazada sig'maydigan String qiymatlarini topadi (SQLite uzunlikni tekshirmaydi)."""
    problems: list[str] = []
    existing = set(inspect(src).get_table_names())
    with src.connect() as conn:
        for table in Base.metadata.sorted_tables:
            if table.name not in existing:
                continue
            for col in table.columns:
                if not isinstance(col.type, String) or not col.type.length:
                    continue
                n, longest = conn.execute(
                    select(func.count(), func.max(func.length(col)))
                    .where(func.length(col) > col.type.length)
                ).one()
                if n:
                    problems.append(f"{table.name}.{col.name}: {n} ta qiymat {col.type.length} belgidan "
                                    f"uzun (eng uzuni {longest})")
    return problems


def copy_database(src_url: str, dst_url: str, progress: Callable[[str], None] = print) -> dict[str, int]:
    src = make_engine(src_url)
    dst = make_engine(dst_url)
    if src.url == dst.url:
        raise ValueError("Manba va maqsad bir xil baza")

    problems = check_lengths(src)
    if problems:
        raise ValueError("Maqsad bazaga sig'maydigan qiymatlar bor:\n  " + "\n  ".join(problems))

    upgrade_db(src)  # manba eski versiyada bo'lsa ham ustunlar to'liq bo'lsin
    upgrade_db(dst)
    tables = Base.metadata.sorted_tables
    with dst.connect() as conn:
        busy = [t.name for t in tables if conn.execute(select(func.count()).select_from(t)).scalar()]
    if busy:
        raise ValueError(f"Maqsad baza bo'sh emas ({', '.join(busy)}). Ma'lumot ustiga yozilmaydi.")

    counts: dict[str, int] = {}
    with src.connect() as sconn, dst.begin() as dconn:
        for table in tables:
            total = 0
            result = sconn.execution_options(stream_results=True).execute(select(table))
            while rows := result.fetchmany(CHUNK):
                dconn.execute(table.insert(), [r._asdict() for r in rows])
                total += len(rows)
                if total % (CHUNK * 20) == 0:
                    progress(f"  {table.name}: {total:,}")
            counts[table.name] = total
            progress(f"{table.name}: {total:,} qator")
        if dst.dialect.name == "postgresql":
            _reset_sequences(dconn)

    with dst.connect() as conn:  # tekshiruv: qatorlar soni teng
        for table in tables:
            got = conn.execute(select(func.count()).select_from(table)).scalar()
            if got != counts[table.name]:
                raise RuntimeError(f"{table.name}: {counts[table.name]} ko'chirildi, maqsadda {got}")
    return counts


def _reset_sequences(conn) -> None:  # noqa: ANN001
    for table in Base.metadata.sorted_tables:
        pk = list(table.primary_key.columns)
        if len(pk) != 1 or pk[0].name != "id":
            continue
        seq = conn.execute(text("SELECT pg_get_serial_sequence(:t, 'id')"), {"t": table.name}).scalar()
        if not seq:
            continue
        conn.execute(
            text(f"SELECT setval(:s, COALESCE((SELECT MAX(id) FROM {table.name}), 0) + 1, false)"),
            {"s": seq},
        )
