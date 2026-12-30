"""FAISS vector store backed by Sentence Transformers embeddings."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import threading
import uuid
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import faiss
import numpy as np
from sentence_transformers import SentenceTransformer

from .config import Settings
from .document_loader import load_and_chunk_document, split_text_into_chunks

logger = logging.getLogger(__name__)

_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "as", "into",
    "about", "what", "when", "where", "who", "which", "how", "why", "much",
    "many", "can", "could", "would", "should", "do", "does", "did", "have",
    "has", "had", "this", "that", "these", "those", "it", "its", "and", "or",
    "but", "if", "not", "no", "me", "my", "our", "your", "i", "we", "you",
    "they", "them", "tell", "give", "show", "find", "list", "please",
    "uploaded", "attached", "file", "files", "document", "documents", "doc",
    "docs", "pdf", "docx", "txt", "according", "mentioned",
}


def _tokenize(text: str) -> list[str]:
    tokens = re.findall(r"[a-z0-9][a-z0-9\-]*", text.lower())
    return [t for t in tokens if len(t) > 1 and t not in _STOPWORDS]


def _get_model_dim(encoder: SentenceTransformer) -> int:
    if hasattr(encoder, "get_embedding_dimension"):
        return int(encoder.get_embedding_dimension())
    return int(encoder.get_sentence_embedding_dimension())


@dataclass
class SearchHit:
    chunk: dict[str, Any]
    score: float


class VectorStore:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.RLock()
        self._encoder: SentenceTransformer | None = None
        self._index: faiss.IndexFlatIP | None = None
        self._chunks: list[dict[str, Any]] = []
        self._documents: list[dict[str, Any]] = []
        self._dim: int | None = None
        # Cached BM25 structures (rebuilt only when chunks change)
        self._bm25_counters: list[Counter] = []
        self._bm25_lens: list[int] = []
        self._bm25_df: Counter = Counter()
        self._bm25_avg_dl: float = 1.0

    def _rebuild_bm25_cache(self) -> None:
        counters: list[Counter] = []
        lens: list[int] = []
        df: Counter = Counter()
        for chunk in self._chunks:
            toks = _tokenize(
                f"{chunk.get('title', '')} {chunk.get('source_name', '')} {chunk.get('text', '')}"
            )
            c = Counter(toks)
            counters.append(c)
            lens.append(len(toks))
            for tok in c.keys():
                df[tok] += 1
        self._bm25_counters = counters
        self._bm25_lens = lens
        self._bm25_df = df
        self._bm25_avg_dl = (sum(lens) / len(lens)) if lens else 1.0

    @property
    def encoder_ready(self) -> bool:
        return self._encoder is not None

    @property
    def total_chunks(self) -> int:
        with self._lock:
            return len(self._chunks)

    @property
    def website_chunks_count(self) -> int:
        with self._lock:
            return sum(1 for c in self._chunks if c.get("source_type") == "website")

    @property
    def documents(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(d) for d in self._documents]

    def load_encoder(self) -> SentenceTransformer:
        with self._lock:
            if self._encoder is None:
                logger.info("Loading embedding model: %s", self.settings.embedding_model)
                self._encoder = SentenceTransformer(self.settings.embedding_model)
                self._dim = _get_model_dim(self._encoder)
                logger.info("Embedding model ready (dim=%d)", self._dim)
            return self._encoder

    def encode(self, texts: list[str]) -> np.ndarray:
        """Return L2-normalized float32 embeddings so inner product equals cosine similarity."""
        if not texts:
            dim = self._dim or 384
            return np.zeros((0, dim), dtype=np.float32)
        encoder = self.load_encoder()
        vectors = encoder.encode(
            texts,
            batch_size=32,
            show_progress_bar=False,
            normalize_embeddings=True,
            convert_to_numpy=True,
        )
        return np.asarray(vectors, dtype=np.float32)

    def _atomic_write_json(self, path: Path, payload: Any) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        tmp.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)

    def _save_state(self) -> None:
        self.settings.storage_dir.mkdir(parents=True, exist_ok=True)
        if self._index is not None:
            tmp_idx = self.settings.faiss_index_path.with_suffix(".index.tmp")
            faiss.write_index(self._index, str(tmp_idx))
            os.replace(tmp_idx, self.settings.faiss_index_path)
        self._atomic_write_json(self.settings.chunks_meta_path, self._chunks)
        self._atomic_write_json(self.settings.documents_registry_path, self._documents)

    def _load_documents_registry(self) -> list[dict[str, Any]]:
        if self.settings.documents_registry_path.exists():
            try:
                data = json.loads(
                    self.settings.documents_registry_path.read_text(encoding="utf-8")
                )
                if isinstance(data, list):
                    return data
            except Exception as exc:
                logger.warning("Failed to read documents registry: %s", exc)
        return []

    def initialize(self, force_rebuild: bool = False) -> dict[str, int]:
        """Load persisted FAISS index if valid, otherwise build from website KB + docs."""
        with self._lock:
            self.settings.ensure_dirs()
            self.load_encoder()
            self._documents = self._load_documents_registry()

            if (
                not force_rebuild
                and self.settings.faiss_index_path.exists()
                and self.settings.chunks_meta_path.exists()
            ):
                try:
                    loaded_index = faiss.read_index(str(self.settings.faiss_index_path))
                    loaded_chunks = json.loads(
                        self.settings.chunks_meta_path.read_text(encoding="utf-8")
                    )
                    if (
                        isinstance(loaded_chunks, list)
                        and loaded_index.ntotal == len(loaded_chunks)
                        and loaded_index.d == self._dim
                        and len(loaded_chunks) > 0
                    ):
                        self._index = loaded_index
                        self._chunks = loaded_chunks
                        self._rebuild_bm25_cache()
                        logger.info("Loaded persisted FAISS index (%d chunks)", len(self._chunks))
                        return self._stats()
                except Exception as exc:
                    logger.warning("Persisted FAISS index invalid, rebuilding: %s", exc)

            return self.rebuild_all()

    def _load_website_kb_chunks(self) -> list[dict[str, Any]]:
        kb_path = self.settings.website_kb_path
        if not kb_path.exists():
            logger.warning("Website KB not found at %s", kb_path)
            return []

        raw = json.loads(kb_path.read_text(encoding="utf-8"))
        entries = raw.get("entries", raw) if isinstance(raw, dict) else raw
        chunks: list[dict[str, Any]] = []

        for entry in entries:
            entry_id = entry.get("id", str(uuid.uuid4())[:8])
            title = entry.get("title", "Health-O-Tech Website")
            category = entry.get("category", "Website")
            source_name = entry.get("source", "website_kb")
            content = str(entry.get("content", "")).strip()
            if not content:
                continue

            pieces = split_text_into_chunks(
                content,
                chunk_size=self.settings.chunk_size,
                chunk_overlap=self.settings.chunk_overlap,
            )
            for idx, piece in enumerate(pieces):
                # Prefix context lightly so standalone chunks remain richly searchable
                enriched = f"{title} ({category})\n{piece}" if title not in piece else piece
                chunks.append(
                    {
                        "chunk_id": f"web-{entry_id}-{idx}",
                        "doc_id": f"web-{entry_id}",
                        "title": title,
                        "source_name": source_name,
                        "source_type": "website",
                        "category": category,
                        "page": None,
                        "text": enriched,
                    }
                )
        return chunks

    def _discover_unregistered_bundled_docs(self) -> list[dict[str, Any]]:
        """Ensure any starter .pdf/.txt/.docx placed directly in knowledge_base/docs is tracked."""
        known_files = {d.get("stored_filename") for d in self._documents}
        docs = list(self._documents)

        for path in sorted(self.settings.docs_dir.iterdir()):
            if not path.is_file():
                continue
            ext = path.suffix.lower()
            if ext not in {".pdf", ".txt", ".docx"}:
                continue
            if path.name in known_files:
                continue

            doc_id = f"doc-{uuid.uuid4().hex[:10]}"
            docs.append(
                {
                    "doc_id": doc_id,
                    "filename": path.name,
                    "stored_filename": path.name,
                    "file_type": ext.lstrip("."),
                    "chunk_count": 0,
                    "size_bytes": path.stat().st_size,
                    "uploaded_at": datetime.now(timezone.utc).isoformat(),
                    "is_bundled": True,
                }
            )
        return docs

    def _build_document_chunks(self, doc_record: dict[str, Any]) -> list[dict[str, Any]]:
        file_path = self.settings.docs_dir / doc_record["stored_filename"]
        if not file_path.exists():
            logger.warning("Document file missing on disk: %s", file_path)
            return []

        raw_chunks = load_and_chunk_document(
            file_path,
            chunk_size=self.settings.chunk_size,
            chunk_overlap=self.settings.chunk_overlap,
        )
        chunks: list[dict[str, Any]] = []
        for idx, rc in enumerate(raw_chunks):
            chunks.append(
                {
                    "chunk_id": f"{doc_record['doc_id']}-{idx}",
                    "doc_id": doc_record["doc_id"],
                    "title": doc_record["filename"],
                    "source_name": doc_record["filename"],
                    "source_type": doc_record["file_type"],
                    "category": "Bundled Guide" if doc_record.get("is_bundled") else "Uploaded Document",
                    "page": rc.page,
                    "text": rc.text,
                }
            )
        return chunks

    def _stats(self) -> dict[str, int]:
        web_count = sum(1 for c in self._chunks if c.get("source_type") == "website")
        doc_count = len(self._chunks) - web_count
        return {
            "website_chunks": web_count,
            "document_chunks": doc_count,
            "total_chunks": len(self._chunks),
        }

    def rebuild_all(self) -> dict[str, int]:
        with self._lock:
            self.settings.ensure_dirs()
            encoder = self.load_encoder()
            dim = self._dim or _get_model_dim(encoder)

            website_chunks = self._load_website_kb_chunks()
            self._documents = self._discover_unregistered_bundled_docs()

            active_docs: list[dict[str, Any]] = []
            doc_chunks: list[dict[str, Any]] = []

            for doc in self._documents:
                file_path = self.settings.docs_dir / doc["stored_filename"]
                if not file_path.exists():
                    continue
                try:
                    built = self._build_document_chunks(doc)
                except Exception as exc:
                    logger.warning("Skipping unreadable doc %s: %s", doc["filename"], exc)
                    continue
                updated = dict(doc)
                updated["chunk_count"] = len(built)
                updated["size_bytes"] = file_path.stat().st_size
                active_docs.append(updated)
                doc_chunks.extend(built)

            self._documents = active_docs
            all_chunks = website_chunks + doc_chunks

            index = faiss.IndexFlatIP(dim)
            if all_chunks:
                vectors = self.encode([c["text"] for c in all_chunks])
                index.add(vectors)

            self._index = index
            self._chunks = all_chunks
            self._rebuild_bm25_cache()
            self._save_state()
            logger.info(
                "Rebuilt FAISS index: %d website chunks + %d doc chunks = %d total",
                len(website_chunks),
                len(doc_chunks),
                len(all_chunks),
            )
            return self._stats()

    def add_uploaded_document(
        self,
        original_filename: str,
        stored_filename: str,
        file_type: str,
        size_bytes: int,
        raw_chunks: list[Any],
    ) -> dict[str, Any]:
        with self._lock:
            doc_id = f"doc-{uuid.uuid4().hex[:10]}"
            doc_record = {
                "doc_id": doc_id,
                "filename": original_filename,
                "stored_filename": stored_filename,
                "file_type": file_type,
                "chunk_count": len(raw_chunks),
                "size_bytes": size_bytes,
                "uploaded_at": datetime.now(timezone.utc).isoformat(),
                "is_bundled": False,
            }

            new_chunks = [
                {
                    "chunk_id": f"{doc_id}-{idx}",
                    "doc_id": doc_id,
                    "title": original_filename,
                    "source_name": original_filename,
                    "source_type": file_type,
                    "category": "Uploaded Document",
                    "page": rc.page,
                    "text": rc.text,
                }
                for idx, rc in enumerate(raw_chunks)
            ]

            vectors = self.encode([c["text"] for c in new_chunks])
            if self._index is None:
                dim = self._dim or vectors.shape[1]
                self._index = faiss.IndexFlatIP(dim)

            self._index.add(vectors)
            self._chunks.extend(new_chunks)
            self._documents.append(doc_record)
            self._rebuild_bm25_cache()
            self._save_state()
            return dict(doc_record)

    def delete_document(self, doc_id: str) -> dict[str, Any] | None:
        with self._lock:
            target = next((d for d in self._documents if d["doc_id"] == doc_id), None)
            if target is None:
                return None

            file_path = self.settings.docs_dir / target["stored_filename"]
            if file_path.exists():
                file_path.unlink(missing_ok=True)

            self._documents = [d for d in self._documents if d["doc_id"] != doc_id]
            self.rebuild_all()
            return dict(target)

    def get_document_chunks(self, doc_id: str) -> list[dict[str, Any]]:
        """Return all indexed chunks belonging to a specific document in reading order."""
        with self._lock:
            return [c for c in self._chunks if c.get("doc_id") == doc_id]

    def find_target_document(self, query: str) -> dict[str, Any] | None:
        """Resolve which uploaded document a summary query refers to."""
        with self._lock:
            if not self._documents:
                return None
            q_low = query.lower()
            # 1. Match explicit filename or stem mentioned in query
            for doc in reversed(self._documents):
                fname = str(doc.get("filename", "")).lower()
                stem = Path(fname).stem.lower().replace("_", " ").replace("-", " ")
                if fname and fname in q_low:
                    return dict(doc)
                if len(stem) >= 4 and stem in q_low.replace("_", " ").replace("-", " "):
                    return dict(doc)
            # 2. Match by file type hint among user-uploaded docs first
            uploaded = [d for d in self._documents if not d.get("is_bundled")]
            pool = uploaded if uploaded else self._documents
            for ext in ("pdf", "docx", "txt"):
                if re.search(rf"\b{ext}\b", q_low):
                    typed = [d for d in pool if d.get("file_type") == ext]
                    if typed:
                        return dict(typed[-1])
            # 3. Default to most recently uploaded user document if available
            if uploaded and re.search(r"\b(uploaded|attached|this|the|my)\s+(doc|document|file|paper|report|pdf|notes|brief)\b", q_low):
                return dict(uploaded[-1])
            if len(uploaded) == 1:
                return dict(uploaded[0])
            return None

    def _compute_lexical_scores(self, query_tokens: list[str]) -> list[float]:
        """Lightweight BM25-style lexical relevance scores using cached token counters."""
        n_docs = len(self._chunks)
        if not query_tokens or n_docs == 0:
            return [0.0] * n_docs
        if len(self._bm25_counters) != n_docs:
            self._rebuild_bm25_cache()

        unique_q = set(query_tokens)
        k1 = 1.5
        b = 0.75
        avg_dl = max(self._bm25_avg_dl, 1.0)
        df = self._bm25_df
        raw_scores: list[float] = []
        for counter, dl in zip(self._bm25_counters, self._bm25_lens):
            score = 0.0
            for q_tok in unique_q:
                tf = counter.get(q_tok, 0)
                if tf == 0:
                    continue
                idf = math.log((n_docs - df.get(q_tok, 0) + 0.5) / (df.get(q_tok, 0) + 0.5) + 1.0)
                denom = tf + k1 * (1.0 - b + b * dl / avg_dl)
                score += idf * (tf * (k1 + 1.0)) / max(denom, 1e-6)
            raw_scores.append(score)

        max_score = max(raw_scores) if raw_scores else 0.0
        if max_score <= 0.0:
            return [0.0] * n_docs
        norm_base = max(max_score, 4.0)
        return [min(s / norm_base, 1.0) for s in raw_scores]

    def search(
        self,
        query: str,
        top_k: int = 5,
        min_score: float = 0.0,
        source_type_hint: str | None = None,
        uploaded_only_hint: bool = False,
    ) -> list[SearchHit]:
        """Hybrid retrieval: FAISS dense cosine similarity + BM25 rare-term boost."""
        with self._lock:
            if self._index is None or self._index.ntotal == 0 or not self._chunks:
                return []

            q_vec = self.encode([query])
            n_total = self._index.ntotal
            scores, indices = self._index.search(q_vec, n_total)

            dense_map: dict[int, float] = {}
            for score_val, idx_val in zip(scores[0], indices[0]):
                idx = int(idx_val)
                if 0 <= idx < len(self._chunks):
                    dense_map[idx] = max(float(score_val), 0.0)

            query_tokens = _tokenize(query)
            lexical_scores = self._compute_lexical_scores(query_tokens)

            # Check if any uploaded docs match the explicit hint (pdf/docx/txt)
            has_hinted_uploads = False
            if source_type_hint or uploaded_only_hint:
                for chunk in self._chunks:
                    is_uploaded = chunk.get("category") == "Uploaded Document"
                    if uploaded_only_hint and is_uploaded:
                        if not source_type_hint or chunk.get("source_type") == source_type_hint:
                            has_hinted_uploads = True
                            break
                    elif source_type_hint and chunk.get("source_type") == source_type_hint:
                        has_hinted_uploads = True
                        break

            ranked: list[tuple[float, float, int]] = []
            for idx, chunk in enumerate(self._chunks):
                dense = dense_map.get(idx, 0.0)
                lex = lexical_scores[idx]
                is_uploaded = chunk.get("category") == "Uploaded Document"
                matches_type = bool(source_type_hint and chunk.get("source_type") == source_type_hint)

                # If user explicitly asked about an uploaded file/type and such docs exist,
                # skip unrelated built-in overview docs discussing file upload features.
                if has_hinted_uploads:
                    if uploaded_only_hint and not is_uploaded:
                        continue
                    if source_type_hint and not matches_type:
                        continue

                # Hybrid score: dense cosine drives semantics; BM25 rescues exact rare terms
                hybrid = 0.72 * dense + 0.28 * lex
                # Keep fallback gate honest: require either meaningful semantic similarity
                # OR strong semantic + rare-term overlap (prevents OOS lexical noise).
                if dense < min_score and not (lex >= 0.45 and dense >= 0.16):
                    continue
                # Expose max(dense, hybrid) bounded to [0, 1] for interpretable relevance %
                final_score = round(min(max(hybrid, dense * 0.95), 1.0), 4)
                ranked.append((final_score, dense, idx))

            ranked.sort(key=lambda t: (t[0], t[1]), reverse=True)

            hits: list[SearchHit] = []
            seen_keys: set[str] = set()
            for final_score, _dense, idx in ranked:
                chunk = self._chunks[idx]
                dedupe_key = f"{chunk.get('source_name')}:{chunk.get('page')}:{chunk.get('text', '')[:80]}"
                if dedupe_key in seen_keys:
                    continue
                seen_keys.add(dedupe_key)
                hits.append(SearchHit(chunk=chunk, score=final_score))
                if len(hits) >= max(top_k, 1):
                    break

            return hits
