"""Hybrid static FAQ engine combining normalized exact lookup and semantic matching."""

from __future__ import annotations

import json
import re
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np

# Signals that the user is explicitly asking about uploaded files/documents,
# so we should route directly to RAG rather than short-circuiting with a static FAQ.
_DOCUMENT_INTENT_PATTERN = re.compile(
    r"\b(uploaded|attached|pdf|docx|txt|document|documents|file|files|report|handout|syllabus|brochure|policy)\b",
    re.IGNORECASE,
)


def _normalize_text(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^a-z0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text)
    return text.strip()


@dataclass
class FaqMatch:
    faq: dict[str, Any]
    score: float
    match_type: str  # "exact" | "semantic"


class FaqEngine:
    def __init__(self, faqs_path: Path, similarity_threshold: float = 0.78) -> None:
        self.faqs_path = faqs_path
        self.similarity_threshold = similarity_threshold
        self._lock = threading.RLock()
        self.faqs: list[dict[str, Any]] = []
        self._exact_map: dict[str, dict[str, Any]] = {}
        self._phrase_embeddings: np.ndarray | None = None
        self._phrase_to_faq: list[dict[str, Any]] = []

    def load(self) -> int:
        with self._lock:
            if not self.faqs_path.exists():
                self.faqs = []
                self._exact_map = {}
                self._phrase_to_faq = []
                self._phrase_embeddings = None
                return 0

            data = json.loads(self.faqs_path.read_text(encoding="utf-8"))
            self.faqs = data if isinstance(data, list) else data.get("faqs", [])
            self._exact_map = {}
            self._phrase_to_faq = []

            for item in self.faqs:
                phrases = [item["question"], *item.get("alternate_questions", [])]
                for phrase in phrases:
                    norm = _normalize_text(phrase)
                    if norm:
                        self._exact_map[norm] = item
                    self._phrase_to_faq.append(item)

            self._phrase_embeddings = None
            return len(self.faqs)

    def build_embeddings(self, encoder_fn) -> None:
        """Encode all FAQ questions and alternate phrasings using the shared SentenceTransformer."""
        with self._lock:
            if not self.faqs:
                self._phrase_embeddings = None
                return

            phrases: list[str] = []
            mapping: list[dict[str, Any]] = []
            for item in self.faqs:
                for phrase in [item["question"], *item.get("alternate_questions", [])]:
                    clean = phrase.strip()
                    if clean:
                        phrases.append(clean)
                        mapping.append(item)

            if not phrases:
                self._phrase_embeddings = None
                self._phrase_to_faq = []
                return

            vectors = encoder_fn(phrases)
            self._phrase_embeddings = np.asarray(vectors, dtype=np.float32)
            self._phrase_to_faq = mapping

    def match(self, query: str, encoder_fn=None) -> FaqMatch | None:
        with self._lock:
            if not self.faqs:
                return None

            # Route explicit uploaded-document queries straight to RAG
            if _DOCUMENT_INTENT_PATTERN.search(query):
                return None

            norm_q = _normalize_text(query)
            if not norm_q:
                return None

            # 1. Exact normalized match
            exact_hit = self._exact_map.get(norm_q)
            if exact_hit is not None:
                return FaqMatch(faq=exact_hit, score=1.0, match_type="exact")

            # 2. Semantic embedding match (cosine similarity via normalized inner product)
            if encoder_fn is not None and self._phrase_embeddings is not None and len(self._phrase_to_faq) > 0:
                q_vec = np.asarray(encoder_fn([query]), dtype=np.float32)[0]
                scores = self._phrase_embeddings @ q_vec
                best_idx = int(np.argmax(scores))
                best_score = float(scores[best_idx])
                if best_score >= self.similarity_threshold:
                    return FaqMatch(
                        faq=self._phrase_to_faq[best_idx],
                        score=round(min(max(best_score, 0.0), 1.0), 4),
                        match_type="semantic",
                    )

            return None
