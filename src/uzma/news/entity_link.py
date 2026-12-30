"""Yangilikni kompaniyaga (ISIN) bog'lash: ticker → lug'at (nom/sinonim) → rapidfuzz (≥ 90).

Lug'at manbalari: `securities` nomlari (qo'shtirnoq ichidagi asosiy nom), `organizations` nomlari,
`aliases.SEED_ALIASES` va bazadagi `entity_aliases`. Kompaniya topilsa, uning barcha aksiya turlari
(oddiy + imtiyozli) bog'lanadi.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz
from sqlalchemy import select

from uzma.news.aliases import SEED_ALIASES
from uzma.news.schema import CompanyRef
from uzma.news.text import match_key

_CORE = re.compile(r"[<\"«“„](.+?)[>\"»“”]")
LEGAL = {"aj", "ak", "atb", "atib", "aitb", "xab", "hab", "ao", "akb", "ilk", "at", "ajs", "mchj", "ooo",
         "jsc", "ojsc"}
GENERIC = {"bank", "banki", "kompaniya", "kompaniyasi", "sugurta", "sanoat", "holding", "invest",
           "agro", "trans", "neft", "gaz"}
MIN_ALIAS_LEN = 4
FUZZY_MIN_LEN = 7
FUZZY_CUTOFF = 90


def _key(text: str) -> str:
    return re.sub(r"\s+", " ", match_key(text).replace("-", " ")).strip()


def core_names(name: str | None) -> list[str]:
    """'<Hamkorbank> ATB' -> ['hamkorbank']; 'ATB "Universal bank"' -> ['universal bank']."""
    if not name:
        return []
    found = [m.group(1) for m in _CORE.finditer(name)] or [name]
    out = []
    for f in found:
        words = [w for w in _key(f).split() if w not in LEGAL]
        k = " ".join(words)
        if len(k) >= MIN_ALIAS_LEN and k not in GENERIC:
            out.append(k)
    return out


@dataclass
class Linker:
    # alias kaliti -> organization kaliti ("org:<id>" yoki "isin:<ISIN>")
    aliases: dict[str, str] = field(default_factory=dict)
    tickers: dict[str, str] = field(default_factory=dict)  # TICKER -> org kaliti
    members: dict[str, list[str]] = field(default_factory=dict)  # org kaliti -> ISIN'lar (oddiy avval)
    org_ids: dict[str, int | None] = field(default_factory=dict)
    _rx: dict[str, re.Pattern] = field(default_factory=dict)

    @classmethod
    def from_db(cls, session) -> Linker:
        from uzma.models.db import EntityAlias, Organization, Security

        secs = session.execute(select(Security.isin, Security.ticker, Security.short_name,
                                      Security.stock_type, Security.organization_id)
                               .where(Security.market_id == "STK")).all()
        orgs = {o.id: o for o in session.execute(select(Organization)).scalars()}
        extra = session.execute(select(EntityAlias.alias, EntityAlias.isin)).all()
        return cls.build(secs, orgs, extra)

    @classmethod
    def build(cls, secs, orgs: dict, extra=()) -> Linker:
        lk = cls()
        by_ticker: dict[str, str] = {}
        for isin, ticker, name, _stype, org_id in sorted(secs, key=lambda r: (r[3] or "")):
            key = f"org:{org_id}" if org_id else f"isin:{isin}"
            lk.members.setdefault(key, []).append(isin)
            lk.org_ids[key] = org_id
            if ticker:
                lk.tickers[ticker.upper()] = key
                by_ticker[ticker.upper()] = key
            for a in core_names(name):
                lk.aliases.setdefault(a, key)
            org = orgs.get(org_id) if org_id else None
            if org is not None:
                for a in core_names(org.short_name):
                    lk.aliases.setdefault(a, key)
        for ticker, names in SEED_ALIASES.items():
            key = by_ticker.get(ticker)
            if key:
                for n in names:
                    a = _key(n)
                    if len(a) >= 3:
                        lk.aliases.setdefault(a, key)
        isin_key = {i: k for k, isins in lk.members.items() for i in isins}
        for alias, isin in extra:
            if isin in isin_key:
                lk.aliases[_key(alias)] = isin_key[isin]
        return lk

    def _pattern(self, alias: str) -> re.Pattern:
        if alias not in self._rx:
            # so'z boshidan; qo'shimchalar ruxsat ("hamkorbankning", "hamkorbanka")
            self._rx[alias] = re.compile(r"(?<![a-z0-9])" + re.escape(alias))
        return self._rx[alias]

    def link(self, title: str, text: str = "", organization_id: int | None = None) -> list[CompanyRef]:
        found: dict[str, tuple[float, str]] = {}

        def add(key: str, conf: float, method: str):
            if key not in found or found[key][0] < conf:
                found[key] = (conf, method)

        if organization_id:  # openinfo fakti: kompaniya aniq
            key = f"org:{organization_id}"
            if key in self.members:
                add(key, 1.0, "openinfo")
        raw = f"{title} {text}"
        for tok in set(re.findall(r"\b[A-Z]{4,6}\b", raw)):
            if tok in self.tickers:
                add(self.tickers[tok], 0.95, "ticker")
        hay = f" {_key(title)} {_key(text)} "
        for alias, key in self.aliases.items():
            if self._pattern(alias).search(hay):
                add(key, 0.9 if len(alias) >= 6 else 0.8, "dictionary")
        for alias, key in self.aliases.items():
            if key in found or len(alias) < FUZZY_MIN_LEN:
                continue
            score = fuzz.partial_ratio(alias, hay, score_cutoff=FUZZY_CUTOFF)
            if score:
                add(key, round(0.85 * score / 100, 3), "fuzzy")
        out = []
        for key, (conf, method) in sorted(found.items(), key=lambda kv: -kv[1][0]):
            for isin in self.members[key]:
                out.append(CompanyRef(isin=isin, confidence=conf, method=method))
        return out

    def org_of(self, isin: str) -> int | None:
        for key, isins in self.members.items():
            if isin in isins:
                return self.org_ids.get(key)
        return None
