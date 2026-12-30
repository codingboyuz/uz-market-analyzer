"""Yangiliklar: ro'yxat (API uchun), belgilash navbati (active learning), o'qitish, baholash."""

from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import func, select

from uzma.database import utcnow
from uzma.models.db import NewsAnalysis, NewsEntity, NewsItem, NewsLabel, NewsSource, Security
from uzma.news.classifier import Registry, Sample, evaluate, train
from uzma.news.embeddings import get_embedder
from uzma.news.rules import FACT_RULES, apply_rules
from uzma.news.schema import CATEGORIES, IMPACTS

log = logging.getLogger(__name__)


# --- ro'yxat ---------------------------------------------------------------------------------
def list_news(sf, *, isin: str | None = None, category: str | None = None, impact: str | None = None,
              min_importance: int | None = None, relevant: bool | None = True, source: str | None = None,
              days: int = 14, limit: int = 100, offset: int = 0) -> dict:
    with sf() as s:
        q = (select(NewsItem, NewsAnalysis, NewsSource)
             .join(NewsAnalysis, NewsAnalysis.news_id == NewsItem.id)
             .join(NewsSource, NewsSource.id == NewsItem.source_id)
             .where(NewsItem.status == "analyzed", NewsItem.collected_at >= utcnow() - timedelta(days=days)))
        if isin:
            sub = select(NewsEntity.news_id).where(NewsEntity.isin == isin)
            q = q.where(NewsItem.id.in_(sub))
        if category:
            q = q.where(NewsAnalysis.category == category)
        if impact:
            q = q.where(NewsAnalysis.impact == impact)
        if min_importance:
            q = q.where(NewsAnalysis.importance >= min_importance)
        if relevant is not None:
            q = q.where(NewsAnalysis.relevant.is_(relevant))
        if source:
            q = q.where(NewsSource.key == source)
        total = s.execute(select(func.count()).select_from(q.subquery())).scalar_one()
        rows = s.execute(q.order_by(func.coalesce(NewsItem.published_at, NewsItem.collected_at).desc(),
                                    NewsItem.id.desc()).limit(limit).offset(offset)).all()
        ids = [r[0].id for r in rows]
        tick = dict(s.execute(select(Security.isin, Security.ticker)).all())
        ents: dict[int, list[dict]] = {}
        for e in s.execute(select(NewsEntity).where(NewsEntity.news_id.in_(ids))).scalars():
            ents.setdefault(e.news_id, []).append({"isin": e.isin, "ticker": tick.get(e.isin, e.isin),
                                                   "confidence": float(e.confidence), "method": e.method})
        labels = {lb.news_id: lb for lb in s.execute(select(NewsLabel).where(NewsLabel.news_id.in_(ids)))
                  .scalars()}
        items = [_row(it, a, src, ents.get(it.id, []), labels.get(it.id)) for it, a, src in rows]
    return {"total": total, "items": items}


def _row(it: NewsItem, a: NewsAnalysis, src: NewsSource, ents: list[dict], label: NewsLabel | None) -> dict:
    return {
        "id": it.id, "title": it.title, "snippet": it.snippet, "url": it.url, "lang": it.lang,
        "published_at": (it.published_at or it.collected_at).isoformat() + "Z",
        "source": {"key": src.key, "name": src.name, "kind": src.kind},
        "fact_number": it.fact_number,
        "companies": ents,
        "analysis": {
            "relevant": a.relevant, "category": a.category, "impact": a.impact, "importance": a.importance,
            "confidence": float(a.confidence), "summary_uz": a.summary_uz, "reason_uz": a.reason_uz,
            "key_numbers": json.loads(a.key_numbers_json or "[]"), "sources": json.loads(a.sources_json),
            "layers": a.layers.split("+"), "model": a.model, "processing_ms": a.processing_ms,
        },
        "label": None if label is None else {
            "relevant": label.relevant, "category": label.category, "impact": label.impact,
            "importance": label.importance, "analysis_correct": label.analysis_correct},
    }


# --- belgilash (active learning) ----------------------------------------------------------------
def label_queue(sf, limit: int = 20) -> dict:
    """Eng noaniq (past ishonchli) belgilanmagan yangiliklar birinchi; rasmiy faktlar chiqarilmaydi."""
    with sf() as s:
        labeled = select(NewsLabel.news_id)
        q = (select(NewsItem, NewsAnalysis, NewsSource)
             .join(NewsAnalysis, NewsAnalysis.news_id == NewsItem.id)
             .join(NewsSource, NewsSource.id == NewsItem.source_id)
             .where(NewsItem.status == "analyzed", NewsItem.fact_number.is_(None),
                    NewsItem.id.not_in(labeled))
             .order_by(NewsAnalysis.confidence, NewsItem.collected_at.desc()).limit(limit))
        rows = s.execute(q).all()
        tick = dict(s.execute(select(Security.isin, Security.ticker)).all())
        ids = [r[0].id for r in rows]
        ents: dict[int, list[dict]] = {}
        for e in s.execute(select(NewsEntity).where(NewsEntity.news_id.in_(ids))).scalars():
            ents.setdefault(e.news_id, []).append({"isin": e.isin, "ticker": tick.get(e.isin, e.isin),
                                                   "confidence": float(e.confidence), "method": e.method})
        n_labels = s.execute(select(func.count()).select_from(NewsLabel)).scalar_one()
        items = [_row(it, a, src, ents.get(it.id, []), None) for it, a, src in rows]
    return {"labeled": n_labels, "items": items}


def save_label(sf, news_id: int, *, relevant: bool | None = None, category: str | None = None,
               impact: str | None = None, importance: int | None = None, isins: list[str] | None = None,
               analysis_correct: bool | None = None) -> dict:
    if category is not None and category not in CATEGORIES:
        raise ValueError(f"noma'lum kategoriya: {category}")
    if impact is not None and impact not in IMPACTS:
        raise ValueError(f"noma'lum ta'sir: {impact}")
    if importance is not None and not 1 <= importance <= 5:
        raise ValueError("muhimlik 1..5")
    with sf.begin() as s:
        if s.get(NewsItem, news_id) is None:
            raise LookupError("yangilik topilmadi")
        lb = s.execute(select(NewsLabel).where(NewsLabel.news_id == news_id)).scalar_one_or_none()
        if lb is None:
            lb = NewsLabel(news_id=news_id)
            s.add(lb)
        if analysis_correct is True and category is None:
            # "to'g'ri" bahosi — tahlil natijasi belgi sifatida qabul qilinadi
            a = s.execute(select(NewsAnalysis).where(NewsAnalysis.news_id == news_id)).scalar_one()
            relevant, category, impact, importance = a.relevant, a.category, a.impact, a.importance
        lb.relevant, lb.category, lb.impact, lb.importance = relevant, category, impact, importance
        lb.isins = ",".join(isins) if isins is not None else lb.isins
        lb.analysis_correct, lb.labeled_at = analysis_correct, utcnow()
    return {"ok": True}


# --- o'qitish ---------------------------------------------------------------------------------
def training_samples(sf) -> list[Sample]:
    out: list[Sample] = []
    with sf() as s:
        q = select(NewsItem, NewsLabel).join(NewsLabel, NewsLabel.news_id == NewsItem.id)
        for it, lb in s.execute(q):
            if lb.relevant is None and lb.category is None:
                continue
            rr = apply_rules(it.title, it.snippet or "", None, has_company=bool(lb.isins))
            out.append(Sample(f"{it.title}. {it.snippet or ''}", rr.flags, lb.relevant,
                              lb.category if lb.relevant is not False else "boshqa", lb.impact,
                              lb.importance, lb.labeled_at or it.collected_at))
        # zaif belgilar: rasmiy faktlar (turi ma'lum)
        for it in s.execute(select(NewsItem).where(NewsItem.fact_number.is_not(None))).scalars():
            if it.fact_number in FACT_RULES:
                cat, imp, importance = FACT_RULES[it.fact_number]
                rr = apply_rules(it.title, it.snippet or "", None, has_company=True)
                out.append(Sample(f"{it.title}. {it.snippet or ''}", rr.flags, True, cat, imp, importance,
                                  it.collected_at, weak=True))
    return out


def train_model(sf, settings, force: bool = False) -> dict:
    samples = training_samples(sf)
    n_user = sum(1 for x in samples if not x.weak)
    reg = Registry(Path(settings.news_models_dir))
    cur = reg.current()
    if not force:
        if n_user < settings.news_min_user_labels:
            return {"trained": False, "reason": f"qo'lda belgilar {n_user} ta, kamida "
                                                f"{settings.news_min_user_labels} kerak", "n_user": n_user}
        if cur and n_user - cur["metrics"].get("n_user", 0) < 100:
            return {"trained": False, "reason": "oxirgi o'qitishdan beri 100 tadan kam yangi belgi",
                    "n_user": n_user}
    emb = get_embedder(settings.news_embedder, settings.news_e5_model)
    clf = train(samples, emb, reg.next_version())
    report = {"version": clf.version, "metrics": clf.metrics}
    old = reg.load(emb)
    if old is not None:
        test = [x for x in sorted(samples, key=lambda z: z.when) if not x.weak][-clf.metrics["n_test"]:]
        new_f1, old_f1 = evaluate(clf, test), evaluate(old, test)
        report.update(old_version=old.version, new_f1=new_f1, old_f1=old_f1)
        mean = lambda d: sum(d.values()) / len(d) if d else 0.0  # noqa: E731
        if mean(new_f1) < mean(old_f1):
            report.update(trained=True, promoted=False,
                          reason="yangi model eskisidan yomon — almashtirilmadi")
            return report
    path = reg.promote(clf)
    report.update(trained=True, promoted=True, path=str(path))
    return report


def source_status(sf) -> list[dict]:
    with sf() as s:
        cnt = dict(s.execute(select(NewsItem.source_id, func.count()).group_by(NewsItem.source_id)).all())
        return [{"key": x.key, "name": x.name, "kind": x.kind, "active": x.active, "allow_llm": x.allow_llm,
                 "items": cnt.get(x.id, 0),
                 "last_success_at": x.last_success_at.isoformat() + "Z" if x.last_success_at else None,
                 "errors": x.consecutive_errors, "last_error": x.last_error,
                 "disabled_reason": x.disabled_reason}
                for x in s.execute(select(NewsSource).order_by(NewsSource.id)).scalars()]


def set_source_active(sf, key: str, active: bool) -> bool:
    with sf.begin() as s:
        x = s.execute(select(NewsSource).where(NewsSource.key == key)).scalar_one_or_none()
        if x is None:
            return False
        x.active = active
        if active:
            x.consecutive_errors, x.disabled_reason, x.disabled_at = 0, None, None
    return True


def news_features(sf, isin: str, as_of: datetime, days: int = 7) -> dict:
    """5-bosqich (bashorat) uchun: `as_of` (UTC) gacha MA'LUM bo'lgan yangiliklar (look-ahead yo'q)."""
    with sf() as s:
        rows = s.execute(
            select(NewsAnalysis.impact, NewsAnalysis.importance, NewsAnalysis.confidence)
            .join(NewsEntity, NewsEntity.news_id == NewsAnalysis.news_id)
            .join(NewsItem, NewsItem.id == NewsAnalysis.news_id)
            .where(NewsEntity.isin == isin, NewsAnalysis.relevant.is_(True),
                   NewsItem.collected_at <= as_of,
                   NewsItem.collected_at > as_of - timedelta(days=days))).all()
    sign = {"ijobiy": 1, "salbiy": -1, "neytral": 0}
    return {"news_count": len(rows),
            "news_sentiment": sum(sign[r.impact] * r.importance * float(r.confidence) for r in rows),
            "news_max_importance": max((r.importance for r in rows), default=0)}
