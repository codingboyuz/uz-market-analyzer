"""ML klassifikator: kategoriya, ta'sir, muhimlik (LogisticRegression, CPU).

* Kirish: matn vektori (embeddings) + qoidalar bayroqlari.
* O'qitish ma'lumoti: qo'lda belgilar (`news_labels`) + openinfo rasmiy faktlari (zaif belgilar —
  turi ma'lum). Birinchi model kamida `news_min_user_labels` qo'lda belgidan keyin.
* Baholash: vaqt bo'yicha bo'linish (oxirgi 20% — test), aniqlik, makro-F1, chalkashlik matritsasi.
* Yangi model eskisidan (shu test to'plamida) yomon bo'lsa — almashtirilmaydi.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import joblib
import numpy as np
from scipy import sparse
from sklearn.feature_extraction import DictVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score

log = logging.getLogger(__name__)
TARGETS = ("relevant", "category", "impact", "importance")


@dataclass
class Sample:
    text: str
    flags: list[str]
    relevant: bool | None
    category: str | None
    impact: str | None
    importance: int | None
    when: datetime
    weak: bool = False


@dataclass
class Prediction:
    relevant: tuple[bool, float] | None
    category: tuple[str, float] | None
    impact: tuple[str, float] | None
    importance: tuple[int, float] | None
    version: str


class NewsClassifier:
    def __init__(self, embedder, models: dict, flags_vec: DictVectorizer, version: str, metrics: dict):
        self.embedder, self.models, self.flags_vec = embedder, models, flags_vec
        self.version, self.metrics = version, metrics

    def _features(self, texts, flags):
        x = self.embedder.encode(texts)
        f = self.flags_vec.transform([{k: 1 for k in fl} for fl in flags])
        return sparse.hstack([x, f]).tocsr()

    def predict(self, text: str, flags: list[str]) -> Prediction:
        x = self._features([text], [flags])
        out = {}
        for t in TARGETS:
            m = self.models.get(t)
            if m is None:
                out[t] = None
                continue
            p = m.predict_proba(x)[0]
            i = int(p.argmax())
            label = m.classes_[i]
            out[t] = (_cast(t, label), float(p[i]))
        return Prediction(out["relevant"], out["category"], out["impact"], out["importance"], self.version)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        joblib.dump({"models": self.models, "flags_vec": self.flags_vec, "version": self.version,
                     "metrics": self.metrics, "embedder": self.embedder.name}, path)


def _cast(target: str, label):
    if target == "importance":
        return int(label)
    if target == "relevant":
        return str(label) == "1"
    return str(label)


def _y(target: str, v):
    if v is None:
        return None
    if target == "relevant":
        return "1" if v else "0"
    return v


def _fit(x, y):
    if len(set(y)) < 2:
        return None
    m = LogisticRegression(max_iter=2000, alpha=0.25, class_weight="balanced")
    m.fit(x, y)
    return m


def train(samples: list[Sample], embedder, version: str, test_share: float = 0.2) -> NewsClassifier:
    samples = sorted(samples, key=lambda s: s.when)
    flags_vec = DictVectorizer()
    flags_vec.fit([{k: 1 for k in s.flags} for s in samples] or [{}])
    clf = NewsClassifier(embedder, {}, flags_vec, version, {})
    x_all = clf._features([s.text for s in samples], [s.flags for s in samples])
    # test faqat QO'LDA belgilanganlardan (zaif belgilar baholashni buzmasin), vaqt bo'yicha oxirgilari
    user_idx = [i for i, s in enumerate(samples) if not s.weak]
    n_test = max(1, int(len(user_idx) * test_share)) if user_idx else 0
    test_idx = set(user_idx[-n_test:]) if n_test else set()
    train_idx = [i for i in range(len(samples)) if i not in test_idx]
    test_list = sorted(test_idx)
    metrics: dict = {"n_train": len(train_idx), "n_test": len(test_list),
                     "n_user": len(user_idx), "trained_at": datetime.now(UTC).isoformat()}
    for t in TARGETS:
        ys = [_y(t, getattr(s, t)) for s in samples]
        tr = [i for i in train_idx if ys[i] is not None]
        m = _fit(x_all[tr], [ys[i] for i in tr]) if tr else None
        clf.models[t] = m
        te = [i for i in test_list if ys[i] is not None]
        if m is not None and te:
            pred = m.predict(x_all[te])
            truth = [ys[i] for i in te]
            labels = sorted(set(truth) | set(pred), key=str)
            metrics[t] = {"accuracy": round(float(accuracy_score(truth, pred)), 4),
                          "macro_f1": round(float(f1_score(truth, pred, average="macro",
                                                           zero_division=0)), 4),
                          "labels": [str(x) for x in labels],
                          "confusion": confusion_matrix(truth, pred, labels=labels).tolist()}
    clf.metrics = metrics
    return clf


def evaluate(clf: NewsClassifier, samples: list[Sample]) -> dict:
    out = {}
    for t in TARGETS:
        rows = [s for s in samples if getattr(s, t) is not None and not s.weak]
        if not rows or clf.models.get(t) is None:
            continue
        x = clf._features([s.text for s in rows], [s.flags for s in rows])
        pred = clf.models[t].predict(x)
        truth = [_y(t, getattr(s, t)) for s in rows]
        out[t] = round(float(f1_score(truth, pred, average="macro", zero_division=0)), 4)
    return out


class Registry:
    """data/models/news_clf_vN.joblib + current.json (joriy versiya va ko'rsatkichlar)."""

    def __init__(self, directory: Path):
        self.dir = directory
        self.current_file = directory / "current.json"

    def current(self) -> dict | None:
        if not self.current_file.exists():
            return None
        return json.loads(self.current_file.read_text(encoding="utf-8"))

    def next_version(self) -> str:
        cur = self.current()
        n = int(cur["version"].lstrip("v")) + 1 if cur else 1
        return f"v{n}"

    def load(self, embedder) -> NewsClassifier | None:
        cur = self.current()
        if not cur:
            return None
        path = self.dir / cur["file"]
        if not path.exists():
            return None
        d = joblib.load(path)
        if d.get("embedder") != embedder.name:
            log.warning("Model %s boshqa embedding (%s) bilan o'qitilgan — ishlatilmaydi",
                        d["version"], d.get("embedder"))
            return None
        return NewsClassifier(embedder, d["models"], d["flags_vec"], d["version"], d["metrics"])

    def promote(self, clf: NewsClassifier) -> Path:
        path = self.dir / f"news_clf_{clf.version}.joblib"
        clf.save(path)
        self.current_file.write_text(json.dumps({"version": clf.version, "file": path.name,
                                                 "metrics": clf.metrics}, ensure_ascii=False, indent=1),
                                     encoding="utf-8")
        return path


def mean_conf(pred: Prediction) -> float:
    vals = [p[1] for p in (pred.relevant, pred.category, pred.impact, pred.importance) if p]
    return float(np.mean(vals)) if vals else 0.0
