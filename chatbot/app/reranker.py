"""Stage-2 Cross-Encoder Reranker for high-precision RAG retrieval.

Uses cross-encoder/ms-marco-MiniLM-L-6-v2 (~90 MB, Apache 2.0, fast on CPU) to jointly
score (query, chunk) pairs after Stage-1 hybrid FAISS + BM25 recall.
Gracefully degrades to Stage-1 ordering if disabled or unavailable.
"""

from __future__ import annotations

import logging
import math
import threading

from sentence_transformers import CrossEncoder

from .config import Settings
from .vector_store import SearchHit

logger = logging.getLogger(__name__)


def _sigmoid(x: float) -> float:
    if x >= 0:
        z = math.exp(-x)
        return 1.0 / (1.0 + z)
    z = math.exp(x)
    return z / (1.0 + z)


class CrossEncoderReranker:
    def __init__(self, settings: Settings) -> None:
        self.enabled = settings.reranker_enabled
        self.model_name = settings.reranker_model
        self.candidates = settings.reranker_candidates
        self._lock = threading.RLock()
        self._model: CrossEncoder | None = None

    @property
    def ready(self) -> bool:
        return self._model is not None

    def load(self) -> bool:
        if not self.enabled:
            logger.info("Cross-encoder reranker disabled via config")
            return False
        with self._lock:
            if self._model is not None:
                return True
            try:
                logger.info("Loading cross-encoder reranker: %s", self.model_name)
                self._model = CrossEncoder(self.model_name)
                logger.info("Cross-encoder reranker ready: %s", self.model_name)
                return True
            except Exception as exc:
                logger.warning("Cross-encoder load failed (%s); falling back to Stage-1 ranking", exc)
                self._model = None
                return False

    def rerank(
        self,
        query: str,
        hits: list[SearchHit],
        top_k: int,
    ) -> list[SearchHit]:
        """Rerank Stage-1 candidate hits using cross-attention precision scoring."""
        if not hits:
            return []
        if not self.ready:
            return hits[:top_k]

        pairs = [(query, str(h.chunk.get("text", ""))[:850]) for h in hits]
        try:
            with self._lock:
                raw_scores = self._model.predict(pairs, show_progress_bar=False)
        except Exception as exc:
            logger.warning("Reranker predict failed (%s); keeping Stage-1 order", exc)
            return hits[:top_k]

        scored: list[tuple[float, float, SearchHit]] = []
        for hit, raw in zip(hits, raw_scores):
            ce_prob = _sigmoid(float(raw))
            # Blend cross-encoder precision with Stage-1 hybrid score so rare exact terms stay respected
            combined = 0.65 * ce_prob + 0.35 * hit.score
            display_score = round(min(max(combined, 0.0), 1.0), 4)
            scored.append((combined, ce_prob, SearchHit(chunk=hit.chunk, score=display_score)))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        # Stage-2 precision gate: reject false-positive Stage-1 lexical matches (e.g. "World Cup" vs "World Health Day")
        if scored and scored[0][1] < 0.05:
            logger.info(
                "Stage-2 reranker rejected low-relevance top hit (ce_prob=%.4f) for query=%r",
                scored[0][1],
                query[:80],
            )
            return []
        return [item[2] for item in scored[:top_k] if item[1] >= 0.02 or item[2].score >= 0.30]
