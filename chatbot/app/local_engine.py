"""Fast, universal local AI answer engine using google/flan-t5-small + semantic evidence ranking.

Runs directly inside Python on CPU (no Ollama desktop app, no GPU, no paid APIs).
Typical response time: ~0.5–2.5 seconds on any laptop.
"""

from __future__ import annotations

import logging
import re
import threading
from dataclasses import dataclass
from typing import Callable

import numpy as np
import torch
from transformers import AutoModelForSeq2SeqLM, AutoTokenizer

from .config import Settings

logger = logging.getLogger(__name__)

_ARTIFACT_PATTERN = re.compile(r"\((applause|laughter|music|cheers|inaudible)\)|\[.*?\]", re.IGNORECASE)
_STOPWORDS = {
    "a", "an", "the", "is", "are", "was", "were", "be", "been", "being",
    "in", "on", "at", "to", "for", "of", "with", "by", "from", "as", "into",
    "and", "or", "but", "if", "not", "no", "this", "that", "it", "its",
    "what", "when", "where", "who", "which", "how", "why", "tell", "me", "about",
    "please", "can", "you", "does", "do", "did", "have", "has", "had",
}


def _content_words(text: str) -> set[str]:
    return {
        w
        for w in re.findall(r"[a-z0-9]{2,}", text.lower())
        if w not in _STOPWORDS
    }


def _split_evidence_units(text: str) -> list[str]:
    """Split retrieved chunk text into crisp, readable facts or sentences."""
    units: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip().lstrip("-•*").strip()
        if not line or len(line) < 12:
            continue
        # Skip redundant auto-prefixed header lines ending with category paren
        if re.match(r"^[^:]+:\s*.*\((Events|Faculty|Projects|Domains|Milestones|Contact|Team|Club Info|Technology)\)$", line):
            continue
        if re.match(r"^[^:]+\((Events|Faculty|Projects|Domains|Milestones|Contact|Team|Club Info|Technology)\)$", line):
            continue
        # Keep structured "Key: Value" lines intact
        if re.match(r"^[A-Z][A-Za-z /&-]{2,28}:\s+", line) and len(line) <= 260:
            units.append(line)
            continue
        # Split prose lines into sentences
        parts = re.split(r"(?<=[.!?])\s+", line)
        for p in parts:
            clean = p.strip()
            if len(clean) < 22:
                continue
            # Skip dangling overlap fragments that start mid-sentence (lowercase or '(')
            if clean[0].islower() or clean.startswith("("):
                continue
            units.append(clean)
    return units


@dataclass
class LocalModelStatus:
    available: bool
    model_installed: bool
    models: list[str]


class LocalFlanEngine:
    """Thread-safe local seq2seq generator paired with embedding-based grounding."""

    def __init__(self, settings: Settings) -> None:
        self.model_name = settings.local_llm_model
        self._lock = threading.RLock()
        self._tokenizer = None
        self._model = None
        self._load_error: str | None = None

    @property
    def ready(self) -> bool:
        return self._model is not None and self._tokenizer is not None

    def load(self) -> bool:
        with self._lock:
            if self.ready:
                return True
            try:
                logger.info("Loading fast local AI model: %s", self.model_name)
                tok = AutoTokenizer.from_pretrained(self.model_name)
                model = AutoModelForSeq2SeqLM.from_pretrained(self.model_name)
                model.eval()
                self._tokenizer = tok
                self._model = model
                self._load_error = None
                logger.info("Local AI model ready: %s", self.model_name)
                return True
            except Exception as exc:
                self._load_error = str(exc)
                logger.warning("Failed to load local AI model %s: %s", self.model_name, exc)
                return False

    def status(self) -> LocalModelStatus:
        return LocalModelStatus(
            available=self.ready,
            model_installed=self.ready,
            models=[self.model_name] if self.ready else [],
        )

    def _is_grounded(self, candidate: str, context_text: str) -> bool:
        """Reject tiny-model artifacts or hallucinated facts not supported by context."""
        if not candidate or len(candidate) < 8:
            return False
        if _ARTIFACT_PATTERN.search(candidate):
            return False
        ctx_words = _content_words(context_text)
        cand_words = _content_words(candidate)
        if not cand_words:
            return False
        # Require at least 65% of content words in the generated lead to be grounded in context
        overlap = len(cand_words & ctx_words) / len(cand_words)
        return overlap >= 0.65

    def _generate_short_lead(self, question: str, context_text: str) -> str | None:
        if not self.ready:
            return None
        prompt = (
            "Answer the question concisely in 1 sentence using only facts from the context.\n\n"
            f"Context: {context_text[:1000]}\n\n"
            f"Question: {question}\n\n"
            "Answer:"
        )
        try:
            with self._lock:
                inputs = self._tokenizer(
                    prompt,
                    return_tensors="pt",
                    truncation=True,
                    max_length=512,
                )
                with torch.inference_mode():
                    out = self._model.generate(
                        **inputs,
                        max_new_tokens=64,
                        do_sample=False,
                        no_repeat_ngram_size=3,
                    )
                text = self._tokenizer.decode(out[0], skip_special_tokens=True).strip()
            text = re.sub(r"\s+", " ", text).strip()
            if self._is_grounded(text, context_text):
                return text
            return None
        except Exception as exc:
            logger.warning("Local model generation failed: %s", exc)
            return None

    def synthesize_answer(
        self,
        question: str,
        source_chunks: list[dict],
        encoder_fn: Callable[[list[str]], np.ndarray],
    ) -> str:
        """Compose a fast, grounded, readable answer with [Source N] citations.

        Combines:
        1. Semantic sentence/fact ranking via Sentence Transformers (exact facts, zero hallucination)
        2. Short grounded lead generated by local Flan-T5-small when concise & verified
        """
        candidates: list[tuple[int, str]] = []
        full_context_parts: list[str] = []

        for idx, chunk in enumerate(source_chunks[:3], start=1):
            raw_text = str(chunk.get("text", "")).strip()
            if not raw_text:
                continue
            full_context_parts.append(raw_text)
            for unit in _split_evidence_units(raw_text):
                # Skip noisy disclaimers
                if unit.lower().startswith("(listed on the /projects"):
                    continue
                candidates.append((idx, unit))

        if not candidates:
            return "I found matching documents, though no readable excerpt was available."

        # Deduplicate while preserving source index
        unique_candidates: list[tuple[int, str]] = []
        seen_norm: set[str] = set()
        for src_idx, text in candidates:
            norm = re.sub(r"\W+", "", text.lower())[:90]
            if norm and norm not in seen_norm:
                seen_norm.add(norm)
                unique_candidates.append((src_idx, text))

        # Rank evidence units semantically against the user's question
        q_vec = np.asarray(encoder_fn([question]), dtype=np.float32)[0]
        unit_vecs = np.asarray(
            encoder_fn([u[1] for u in unique_candidates[:28]]),
            dtype=np.float32,
        )
        scores = unit_vecs @ q_vec

        # Keep top grounded units (prefer primary Source 1 slightly)
        scored_items: list[tuple[float, int, str]] = []
        for (src_idx, text), sim in zip(unique_candidates[:28], scores):
            boost = 0.04 if src_idx == 1 else (0.02 if src_idx == 2 else 0.0)
            scored_items.append((float(sim) + boost, src_idx, text))
        scored_items.sort(key=lambda x: x[0], reverse=True)

        # Select up to 4 concise, non-overlapping factual statements
        selected: list[tuple[int, str]] = []
        selected_norms: list[str] = []
        for _score, src_idx, text in scored_items:
            low = text.lower()
            if any(low in s or s in low for s in selected_norms):
                continue
            selected.append((src_idx, text))
            selected_norms.append(low)
            if len(selected) >= 4:
                break

        top_context = "\n".join(text for _i, text in selected)
        if not top_context:
            top_context = "\n".join(full_context_parts[:2])

        # Generate a fast direct lead sentence via Flan-T5-small
        lead = self._generate_short_lead(question, top_context)

        # Format cleanly without repeating the lead verbatim inside the bullets
        lines: list[str] = []
        if lead:
            primary_src = selected[0][0] if selected else 1
            lead_clean = lead.rstrip(".")
            if not lead_clean.endswith("?") and not lead_clean.endswith("!"):
                lead_clean += "."
            lines.append(f"**{lead_clean}** [Source {primary_src}]")

        lead_words = _content_words(lead) if lead else set()
        bullet_lines: list[str] = []
        for src_idx, text in selected:
            # Skip bullet only if nearly identical to generated lead
            if lead:
                t_words = _content_words(text)
                if t_words and len(t_words - lead_words) <= 1 and len(t_words) <= len(lead_words) + 1:
                    continue
            bullet_lines.append(f"- {text} [Source {src_idx}]")

        if not lines and bullet_lines:
            # Promote first factual statement as the opening sentence
            first_src, first_txt = selected[0]
            lines.append(f"{first_txt} [Source {first_src}]")
            bullet_lines = [f"- {t} [Source {i}]" for i, t in selected[1:]]

        if bullet_lines:
            if lines:
                lines.append("")
            lines.extend(bullet_lines[:3])

        return "\n".join(lines).strip()

    def summarize_document(
        self,
        doc_record: dict,
        chunks: list[dict],
        encoder_fn: Callable[[list[str]], np.ndarray],
        max_points: int = 6,
    ) -> tuple[str, list[dict]]:
        """Whole-document summarization across ALL chunks/pages using MMR diversity.

        Returns (summary_markdown, representative_chunks).
        """
        units: list[tuple[str, int | None, dict]] = []
        seen_norm: set[str] = set()
        for chunk in chunks:
            page = chunk.get("page")
            for u in _split_evidence_units(str(chunk.get("text", ""))):
                norm = re.sub(r"\W+", "", u.lower())[:85]
                if not norm or norm in seen_norm:
                    continue
                seen_norm.add(norm)
                units.append((u, page, chunk))

        filename = doc_record.get("filename", "document")
        if not units:
            return f"No readable text was found inside **{filename}**.", chunks[:2]

        # Embed all unique units (capped for speed on very huge PDFs)
        pool = units[:80]
        vecs = np.asarray(encoder_fn([u[0] for u in pool]), dtype=np.float32)
        centroid = vecs.mean(axis=0)
        norm_c = float(np.linalg.norm(centroid)) or 1.0
        centroid = centroid / norm_c
        relevance = vecs @ centroid

        # Maximal Marginal Relevance (MMR) selection for broad multi-page coverage
        selected_indices: list[int] = []
        candidate_indices = list(range(len(pool)))
        lam = 0.68  # balance representativeness vs diversity across sections/pages

        while candidate_indices and len(selected_indices) < min(max_points, len(pool)):
            if not selected_indices:
                best_idx = max(candidate_indices, key=lambda i: float(relevance[i]))
            else:
                sel_vecs = vecs[selected_indices]
                best_idx = max(
                    candidate_indices,
                    key=lambda i: lam * float(relevance[i]) - (1.0 - lam) * float(np.max(sel_vecs @ vecs[i])),
                )
            selected_indices.append(best_idx)
            candidate_indices.remove(best_idx)

        # Keep selected highlights in original document reading order
        selected_indices.sort()
        selected_units = [pool[i] for i in selected_indices]
        pages = sorted({p for _t, p, _c in selected_units if isinstance(p, int)})
        total_chunks = len(chunks)

        # Generate a concise 1-sentence overview lead with Flan-T5-small
        joined = " ".join(t for t, _p, _c in selected_units)[:950]
        lead = self._generate_short_lead(
            f"What is {filename} mainly about?",
            joined,
        )

        page_span = (
            f" • pages {', '.join(str(p) for p in pages)}"
            if pages
            else ""
        )
        header_line = f"**Summary of {filename}** ({total_chunks} {'section' if total_chunks == 1 else 'sections'}{page_span})"
        lines = [header_line]
        if lead:
            lead_clean = lead.rstrip(".")
            if not lead_clean.endswith(("?", "!")):
                lead_clean += "."
            lines.append("")
            lines.append(lead_clean)

        lines.append("")
        lines.append("**Key Points:**")
        rep_chunks: list[dict] = []
        seen_chunk_ids: set[str] = set()
        for text, page, chunk in selected_units:
            page_tag = f" *(p. {page})*" if page else ""
            lines.append(f"- {text}{page_tag}")
            cid = str(chunk.get("chunk_id", ""))
            if cid and cid not in seen_chunk_ids and len(rep_chunks) < 5:
                seen_chunk_ids.add(cid)
                rep_chunks.append(chunk)

        return "\n".join(lines), rep_chunks or chunks[:3]
