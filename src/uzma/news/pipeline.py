"""Yangilik tahlili oqimi: takror → qoidalar → kompaniyaga bog'lash → ML → (ixtiyoriy) LLM → saqlash.

Har maydon qaysi qatlamdan kelgani `sources` da yoziladi (rules | ml:vN | llm:<backend> | openinfo).
LLM ishlamasa ham chiqish formati bir xil (shablon asosida qisqa xulosa).
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from rapidfuzz import fuzz, process
from sqlalchemy import select

from uzma.models.db import NewsAnalysis, NewsEntity, NewsItem, NewsSource, Security
from uzma.news import budget
from uzma.news.analyzers.base import PROMPT_VERSION, Analyzer, Candidate
from uzma.news.classifier import NewsClassifier, Registry
from uzma.news.embeddings import cosine_max, get_embedder
from uzma.news.entity_link import Linker
from uzma.news.rules import RuleResult, apply_rules, key_numbers
from uzma.news.schema import CATEGORY_UZ, CompanyRef, NewsResult
from uzma.news.text import match_key

log = logging.getLogger(__name__)
MARKET_SOURCES = ("openinfo_news", "openinfo_analytics")
IMPACT_UZ = {"ijobiy": "ijobiy", "salbiy": "salbiy", "neytral": "neytral"}


def _now() -> datetime:
    return datetime.now(UTC).replace(tzinfo=None)


def make_analyzer(settings) -> Analyzer | None:
    try:
        if settings.llm_backend == "ollama":
            from uzma.news.analyzers.ollama import OllamaAnalyzer

            return OllamaAnalyzer(settings.ollama_url, settings.ollama_model, settings.ollama_timeout)
        if settings.llm_backend == "claude":
            from uzma.news.analyzers.claude import ClaudeAnalyzer

            return ClaudeAnalyzer(settings.claude_model, settings.anthropic_api_key,
                                  settings.claude_input_price_per_mtok, settings.claude_output_price_per_mtok)
    except Exception as e:  # noqa: BLE001 — LLM yo'qligi tizimni to'xtatmaydi
        log.warning("LLM backend %s yuklanmadi: %r — LLM'siz davom etamiz", settings.llm_backend, e)
    return None


@dataclass
class Stats:
    processed: int = 0
    duplicates: int = 0
    relevant: int = 0
    llm_calls: int = 0
    llm_errors: int = 0
    errors: int = 0
    ms: list[int] = field(default_factory=list)

    def as_dict(self) -> dict:
        avg = round(sum(self.ms) / len(self.ms), 1) if self.ms else 0
        return {"processed": self.processed, "duplicates": self.duplicates, "relevant": self.relevant,
                "llm_calls": self.llm_calls, "llm_errors": self.llm_errors, "errors": self.errors,
                "avg_ms": avg, "max_ms": max(self.ms) if self.ms else 0}


def item_text(item: NewsItem) -> tuple[str, str]:
    return item.title or "", item.snippet or ""


def template_summary(res: NewsResult, names: dict[str, tuple[str, str]], title: str) -> str:
    who = ""
    if res.companies:
        tick = []
        for c in res.companies:
            t = names.get(c.isin, (c.isin, ""))[0]
            if t not in tick:
                tick.append(t)
        who = ", ".join(tick[:3]) + ": "
    if not res.relevant:
        return f"Bozorga bevosita aloqasi aniqlanmadi. {title}"[:400]
    return (f"{who}{CATEGORY_UZ[res.category]}. Ta'sir: {IMPACT_UZ[res.impact]} "
            f"(ishonch {round(res.confidence * 100)}%). {title}")[:600]


class NewsPipeline:
    def __init__(self, sf, settings, analyzer: Analyzer | None = None, use_llm: bool = True):
        self.sf, self.settings = sf, settings
        self.embedder = get_embedder(settings.news_embedder, settings.news_e5_model)
        self.registry = Registry(settings.news_models_dir)
        self.classifier: NewsClassifier | None = self.registry.load(self.embedder)
        self.analyzer = analyzer if analyzer is not None else (make_analyzer(settings) if use_llm else None)
        with sf() as s:
            self.linker = Linker.from_db(s)
            self.names = {r.isin: (r.ticker or r.isin, r.short_name or "") for r in
                          s.execute(select(Security.isin, Security.ticker, Security.short_name)
                                    .where(Security.market_id == "STK"))}

    # --- takrorlar ---------------------------------------------------------------------------
    def _recent(self, s, item: NewsItem):
        since = (item.collected_at or _now()) - timedelta(hours=self.settings.news_dedup_hours)
        rows = s.execute(select(NewsItem.id, NewsItem.story_id, NewsItem.title, NewsItem.snippet)
                         .where(NewsItem.collected_at >= since, NewsItem.id != item.id,
                                NewsItem.status.in_(("analyzed", "duplicate")),
                                NewsItem.fact_number.is_(None))).all()
        return rows

    def find_duplicate(self, s, item: NewsItem) -> int | None:
        if item.fact_number:  # rasmiy faktlar o'z id'si bilan noyob
            return None
        rows = self._recent(s, item)
        if not rows:
            return None
        mat = self.embedder.encode([f"{r.title} {r.snippet or ''}"[:600] for r in rows])
        vec = self.embedder.encode([f"{item.title} {item.snippet or ''}"[:600]])
        sim, i = cosine_max(vec, mat)
        if sim >= self.settings.news_dedup_similarity:
            return rows[i].story_id or rows[i].id
        return None

    # --- LLM uchun nomzodlar -----------------------------------------------------------------
    def candidates(self, refs: list[CompanyRef], title: str, text: str, limit: int = 12) -> list[Candidate]:
        isins = [r.isin for r in refs]
        if len(isins) < limit:
            hay = match_key(f"{title} {text}")[:800]
            for alias, _score, _ in process.extract(hay, list(self.linker.aliases), scorer=fuzz.partial_ratio,
                                                    limit=limit):
                for isin in self.linker.members[self.linker.aliases[alias]][:1]:
                    if isin not in isins:
                        isins.append(isin)
        return [Candidate(i, *self.names.get(i, (i, ""))) for i in isins[:limit]]

    # --- asosiy ------------------------------------------------------------------------------
    def analyze(self, s, item: NewsItem, source: NewsSource | None) -> tuple[NewsResult, dict]:
        title, text = item_text(item)
        refs = self.linker.link(title, text, item.organization_id)
        rr: RuleResult = apply_rules(title, text, item.fact_number, has_company=bool(refs))
        if source is not None and source.kind in MARKET_SOURCES and not rr.relevant:
            rr.relevant, rr.importance = True, max(rr.importance, 2)
            rr.flags.append(f"src:{source.kind}")
            rr.reason += " Manba: birjaning rasmiy yangiliklari."
        base = "openinfo" if rr.exact else "rules"
        res = NewsResult(relevant=rr.relevant, companies=refs, category=rr.category, impact=rr.impact,
                         importance=rr.importance, confidence=rr.confidence, reason_uz=rr.reason,
                         key_numbers=key_numbers(f"{title}. {text}"),
                         sources={"relevant": base, "category": base, "impact": base, "importance": base,
                                  "companies": refs[0].method if refs else "none", "summary": "template"})
        meta: dict = {"layers": ["rules"], "model": None, "tokens_in": None, "tokens_out": None,
                      "cost": None, "raw": None, "prompt_version": None}
        # ML: rasmiy faktlarda qoidalar ustun
        if self.classifier is not None and not rr.exact:
            pred = self.classifier.predict(f"{title}. {text}", rr.flags)
            tag = f"ml:{pred.version}"
            meta["layers"].append(tag)
            confs = []
            preds = (("relevant", pred.relevant), ("category", pred.category), ("impact", pred.impact),
                     ("importance", pred.importance))
            for fld, p in preds:
                if p is None:
                    continue
                val, prob = p
                if val == getattr(res, fld):
                    confs.append(min(0.95, max(prob, rr.confidence) + 0.05))
                elif prob > rr.confidence:
                    setattr(res, fld, val)
                    res.sources[fld] = tag
                    confs.append(prob * 0.9)  # qatlamlar kelishmadi — ishonch pasayadi
                else:
                    confs.append(rr.confidence * 0.9)
            if confs:
                res.confidence = round(sum(confs) / len(confs), 3)
            res.reason_uz = f"{rr.reason} ML ({pred.version}) bilan tekshirildi."
        # LLM: faqat kerak bo'lsa, ruxsat va byudjet doirasida
        need = (res.importance >= 4 or res.confidence < 0.6 or (rr.relevant and not refs))
        if (self.analyzer is not None and need and not rr.exact
                and (source is None or source.allow_llm) and rr.relevant):
            ok, why = budget.can_call(s, self.settings, self.analyzer.backend)
            if not ok:
                meta["llm_skipped"] = why
            else:
                hints = f"qoidalar: {rr.category}/{rr.impact}/{rr.importance}"
                out = self.analyzer.analyze(title, text, self.candidates(refs, title, text), hints)
                budget.record(s, self.analyzer.backend, out.model, item.id, out.input_tokens,
                              out.output_tokens, out.cost_usd, out.latency_ms,
                              ok=out.output is not None, error=out.error)
                meta.update(tokens_in=out.input_tokens, tokens_out=out.output_tokens, cost=out.cost_usd,
                            model=out.model, prompt_version=PROMPT_VERSION)
                meta["llm_ok"] = out.output is not None
                if out.output is not None:
                    o = out.output
                    tag = f"llm:{self.analyzer.backend}"
                    meta["layers"].append(tag)
                    meta["raw"] = out.raw
                    res.relevant, res.category, res.impact = o.relevant, o.category, o.impact
                    res.importance, res.confidence = o.importance, round(o.confidence, 3)
                    res.summary_uz, res.reason_uz = o.summary_uz, o.reason_uz
                    if o.key_numbers:
                        res.key_numbers = o.key_numbers
                    known = {c.isin for c in res.companies}
                    for i in o.company_isins:
                        if i not in known:
                            res.companies.append(CompanyRef(isin=i, confidence=0.75, method="llm"))
                    for f in ("relevant", "category", "impact", "importance", "summary"):
                        res.sources[f] = tag
                    if o.company_isins and not refs:
                        res.sources["companies"] = tag
                else:
                    meta["llm_error"] = out.error
        if not res.summary_uz:
            res.summary_uz = template_summary(res, self.names, title)
        return res, meta

    def save(self, s, item: NewsItem, res: NewsResult, meta: dict, ms: int) -> NewsAnalysis:
        a = s.execute(select(NewsAnalysis).where(NewsAnalysis.news_id == item.id)).scalar_one_or_none()
        if a is None:
            a = NewsAnalysis(news_id=item.id)
            s.add(a)
        a.relevant, a.category, a.impact = res.relevant, res.category, res.impact
        a.importance = res.importance
        a.confidence = Decimal(str(res.confidence))
        a.summary_uz, a.reason_uz = res.summary_uz, res.reason_uz
        a.key_numbers_json = json.dumps([k.model_dump() for k in res.key_numbers], ensure_ascii=False)
        a.sources_json = json.dumps(res.sources, ensure_ascii=False)
        a.layers = "+".join(meta["layers"])[:64]
        a.model, a.prompt_version = meta.get("model"), meta.get("prompt_version")
        a.raw_json = json.dumps(meta["raw"], ensure_ascii=False) if meta.get("raw") else None
        a.tokens_in, a.tokens_out = meta.get("tokens_in"), meta.get("tokens_out")
        a.cost_usd = Decimal(str(round(meta["cost"], 6))) if meta.get("cost") is not None else None
        a.processing_ms, a.created_at = ms, _now()
        for e in s.execute(select(NewsEntity).where(NewsEntity.news_id == item.id)).scalars():
            s.delete(e)
        s.flush()
        seen = set()
        for c in res.companies:
            if c.isin in seen:
                continue
            seen.add(c.isin)
            s.add(NewsEntity(news_id=item.id, isin=c.isin, organization_id=self.linker.org_of(c.isin),
                             confidence=Decimal(str(c.confidence)), method=c.method))
        item.status = "analyzed"
        return a

    def process_item(self, s, item: NewsItem, source: NewsSource | None, stats: Stats) -> None:
        t0 = time.perf_counter()
        dup = self.find_duplicate(s, item)
        if dup is not None:
            item.story_id, item.status = dup, "duplicate"
            stats.duplicates += 1
            return
        item.story_id = item.id
        res, meta = self.analyze(s, item, source)
        ms = int((time.perf_counter() - t0) * 1000)
        self.save(s, item, res, meta, ms)
        stats.processed += 1
        stats.relevant += int(res.relevant)
        stats.ms.append(ms)
        if "llm_ok" in meta:
            stats.llm_calls += 1
            stats.llm_errors += int(not meta["llm_ok"])

    def process_pending(self, limit: int = 500, reprocess: bool = False) -> Stats:
        stats = Stats()
        with self.sf() as s:
            q = select(NewsItem).order_by(NewsItem.collected_at, NewsItem.id).limit(limit)
            q = q.where(NewsItem.status.in_(("new", "error", "analyzed", "duplicate") if reprocess
                                            else ("new",)))
            items = list(s.execute(q).scalars())
            sources = {x.id: x for x in s.execute(select(NewsSource)).scalars()}
            for item in items:
                try:
                    with s.begin_nested():
                        self.process_item(s, item, sources.get(item.source_id), stats)
                except Exception:  # noqa: BLE001 — bitta yangilik butun oqimni to'xtatmasin
                    log.exception("Yangilik %s tahlilida xato", item.id)
                    item.status = "error"
                    stats.errors += 1
                s.flush()
            s.commit()
        return stats
