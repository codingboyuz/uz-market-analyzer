"""Matn vektorlari (takrorlarni topish va ML uchun).

* `hashing` (default): belgi n-gramlari (3–5) + HashingVectorizer. Yuklab olish yo'q, RAM ~0,
  bir yangilikka < 1 ms. Turli tillardagi bir xil yangilikni tanimaydi (faqat bir tildagi
  takrorlar), lekin klassifikator uchun yetarli boshlang'ich asos.
* `e5` (ixtiyoriy): `intfloat/multilingual-e5-small` (sentence-transformers, ~470 MB, CPU).
  O'rnatish: `pip install -e .[embeddings]`, `.env`: `UZMA_NEWS_EMBEDDER=e5`.
"""

from __future__ import annotations

import logging
from functools import lru_cache

import numpy as np
from scipy import sparse
from sklearn.feature_extraction.text import HashingVectorizer

from uzma.news.text import match_key

log = logging.getLogger(__name__)


class HashingEmbedder:
    name = "hashing-char3-5"

    def __init__(self, n_features: int = 2**18):
        self.vec = HashingVectorizer(analyzer="char_wb", ngram_range=(3, 5), n_features=n_features,
                                     alternate_sign=False, norm="l2")

    def encode(self, texts: list[str]):
        return self.vec.transform([match_key(t) for t in texts])  # siyrak (sparse), l2-normallangan


class E5Embedder:
    name = "e5-small"

    def __init__(self, model: str):
        from sentence_transformers import SentenceTransformer  # ixtiyoriy bog'liqlik

        self.model = SentenceTransformer(model, device="cpu")

    def encode(self, texts: list[str]):
        emb = self.model.encode([f"query: {t}" for t in texts], normalize_embeddings=True,
                                batch_size=16, show_progress_bar=False)
        return sparse.csr_matrix(np.asarray(emb, dtype=np.float32))


@lru_cache(maxsize=2)
def get_embedder(kind: str = "hashing", model: str = "intfloat/multilingual-e5-small"):
    if kind == "e5":
        try:
            return E5Embedder(model)
        except Exception as e:  # noqa: BLE001 — o'rnatilmagan bo'lsa yiqilmaymiz
            log.warning("e5 embedding yuklanmadi (%r) — hashing ishlatiladi", e)
    return HashingEmbedder()


def cosine_max(vec, matrix) -> tuple[float, int]:
    """Bitta vektorning matritsadagi eng o'xshash qatori (ikkalasi l2-normallangan)."""
    if matrix is None or matrix.shape[0] == 0:
        return 0.0, -1
    sims = (matrix @ vec.T).toarray().ravel()
    i = int(sims.argmax())
    return float(sims[i]), i
