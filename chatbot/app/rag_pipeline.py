"""Hybrid AI Chatbot pipeline: Static FAQ -> FAISS Vector RAG -> Ollama LLM -> Fallback."""

from __future__ import annotations

import asyncio
import re
import time
from collections import OrderedDict
from collections.abc import AsyncIterator
from typing import Any

from .config import Settings
from .faq_engine import FaqEngine
from .llm_client import INSUFFICIENT_CONTEXT_TOKEN, OllamaClient
from .local_engine import LocalFlanEngine
from .reranker import CrossEncoderReranker
from .schemas import ChatHistoryItem, ChatResponse, SourceReference
from .vector_store import SearchHit, VectorStore

_SUMMARY_INTENT_PATTERN = re.compile(
    r"\b(summarize|summary|summarise|overview|tl;?dr|key\s+points|main\s+points|highlights|gist)\b",
    re.IGNORECASE,
)

_GREETING_PATTERN = re.compile(
    r"^(hi|hello|hey|hii+|hola|namaste|good\s+(morning|afternoon|evening)|greetings|yo)\b[!.\s]*$",
    re.IGNORECASE,
)

_UPLOADED_HINT_PATTERN = re.compile(r"\b(uploaded|attached|my\s+file|my\s+document|this\s+document)\b", re.IGNORECASE)
_PDF_HINT_PATTERN = re.compile(r"\bpdf\b", re.IGNORECASE)
_DOCX_HINT_PATTERN = re.compile(r"\b(docx|word\s+doc(?:ument)?)\b", re.IGNORECASE)
_TXT_HINT_PATTERN = re.compile(r"\b(txt|text\s+file)\b", re.IGNORECASE)


def _detect_document_hints(query: str) -> tuple[str | None, bool]:
    uploaded_hint = bool(_UPLOADED_HINT_PATTERN.search(query))
    if _PDF_HINT_PATTERN.search(query):
        return "pdf", uploaded_hint
    if _DOCX_HINT_PATTERN.search(query):
        return "docx", uploaded_hint
    if _TXT_HINT_PATTERN.search(query):
        return "txt", uploaded_hint
    return None, uploaded_hint

DEFAULT_SUGGESTIONS = [
    "What is Health-O-Tech?",
    "Who are the faculty coordinators?",
    "Tell me about Run Riot '26",
    "How can I join the club?",
]

FALLBACK_ANSWER = (
    "I couldn't find enough verified information in the Health-O-Tech knowledge base "
    "or uploaded documents to answer that accurately.\n\n"
    "You can try:\n"
    "- Rephrasing your question around club events, domains, projects, or faculty coordinators\n"
    "- Uploading a relevant **PDF, TXT, or DOCX** document using the **paperclip button** in the message bar\n"
    "- Reaching the team directly at **healthotech@vitbhopal.ac.in** or **@healthtech_vitb** on Instagram"
)


def _truncate_snippet(text: str, max_len: int = 260) -> str:
    clean = " ".join(text.split())
    if len(clean) <= max_len:
        return clean
    cut = clean[:max_len].rsplit(" ", 1)[0]
    return f"{cut}..."


def _build_sources(hits: list[SearchHit]) -> list[SourceReference]:
    sources: list[SourceReference] = []
    for hit in hits:
        c = hit.chunk
        source_type = c.get("source_type", "website")
        if source_type not in ("faq", "website", "pdf", "docx", "txt"):
            source_type = "website"
        sources.append(
            SourceReference(
                title=c.get("title", "Health-O-Tech Knowledge Base"),
                source_name=c.get("source_name", "website_kb"),
                source_type=source_type,
                category=c.get("category", "Website"),
                page=c.get("page"),
                score=hit.score,
                snippet=_truncate_snippet(c.get("text", "")),
            )
        )
    return sources


def _format_retrieval_only_answer(hits: list[SearchHit]) -> str:
    lines = [
        "I found relevant information in the knowledge base. Here are the top matching excerpts:"
    ]
    for i, hit in enumerate(hits[:3], start=1):
        c = hit.chunk
        page_label = f" (p. {c['page']})" if c.get("page") else ""
        lines.append(
            f"\n**[Source {i}] {c.get('title', 'Document')}{page_label}**\n"
            f"{_truncate_snippet(c.get('text', ''), 320)}"
        )
    return "\n".join(lines)


class HybridChatbotPipeline:
    def __init__(
        self,
        settings: Settings,
        faq_engine: FaqEngine,
        vector_store: VectorStore,
        llm_client: OllamaClient,
        local_engine: LocalFlanEngine | None = None,
        reranker: CrossEncoderReranker | None = None,
    ) -> None:
        self.settings = settings
        self.faq_engine = faq_engine
        self.vector_store = vector_store
        self.llm_client = llm_client
        self.local_engine = local_engine
        self.reranker = reranker
        # Small LRU cache invalidated automatically whenever index size changes
        self._cache: OrderedDict[tuple[str, int, int], dict[str, Any]] = OrderedDict()
        self._cache_max = 64

    def _retrieve_two_stage(
        self,
        query: str,
        k: int,
        source_type_hint: str | None,
        uploaded_only_hint: bool,
    ) -> list[SearchHit]:
        """Stage-1 Hybrid FAISS+BM25 recall -> Stage-2 Cross-Encoder precision reranking."""
        use_reranker = self.reranker is not None and self.reranker.ready
        stage1_k = max(k, self.reranker.candidates) if use_reranker else k
        candidates = self.vector_store.search(
            query=query,
            top_k=stage1_k,
            min_score=self.settings.rag_min_score,
            source_type_hint=source_type_hint,
            uploaded_only_hint=uploaded_only_hint,
        )
        if not candidates or not use_reranker:
            return candidates[:k]
        return self.reranker.rerank(query=query, hits=candidates, top_k=k)

    def _try_document_summary(self, query: str) -> tuple[str, list[SourceReference], str] | None:
        """Whole-document MMR + Flan-T5 summary when user asks to summarize a file."""
        if not _SUMMARY_INTENT_PATTERN.search(query) or self.local_engine is None:
            return None
        target_doc = self.vector_store.find_target_document(query)
        if target_doc is None:
            return None
        doc_chunks = self.vector_store.get_document_chunks(target_doc["doc_id"])
        if not doc_chunks:
            return None
        summary_md, rep_chunks = self.local_engine.summarize_document(
            target_doc,
            doc_chunks,
            self.vector_store.encode,
        )
        sources = [
            SourceReference(
                title=c.get("title", target_doc["filename"]),
                source_name=c.get("source_name", target_doc["filename"]),
                source_type=c.get("source_type", "txt")
                if c.get("source_type") in ("faq", "website", "pdf", "docx", "txt")
                else "txt",
                category=c.get("category", "Uploaded Document"),
                page=c.get("page"),
                score=1.0,
                snippet=_truncate_snippet(c.get("text", "")),
            )
            for c in rep_chunks
        ]
        return summary_md, sources, target_doc["filename"]

    @property
    def _use_local_engine(self) -> bool:
        return self.settings.ai_engine != "ollama" and self.local_engine is not None

    def _cache_key(self, query: str, k: int) -> tuple[str, int, int]:
        norm = re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", query.lower())).strip()
        return (norm, k, self.vector_store.total_chunks)

    def _cache_get(self, key: tuple[str, int, int]) -> dict[str, Any] | None:
        item = self._cache.get(key)
        if item is not None:
            self._cache.move_to_end(key)
        return item

    def _cache_set(self, key: tuple[str, int, int], value: dict[str, Any]) -> None:
        self._cache[key] = value
        self._cache.move_to_end(key)
        while len(self._cache) > self._cache_max:
            self._cache.popitem(last=False)

    async def answer(
        self,
        message: str,
        history: list[ChatHistoryItem] | None = None,
        use_faq: bool = True,
        top_k: int | None = None,
    ) -> ChatResponse:
        start = time.perf_counter()
        query = message.strip()
        k = top_k or self.settings.rag_top_k

        # 0. Friendly greeting shortcut
        if _GREETING_PATTERN.match(query):
            elapsed = int((time.perf_counter() - start) * 1000)
            return ChatResponse(
                answer=(
                    "Hey! I'm the **Health-O-Tech AI Assistant**. "
                    "Ask me anything about the club, our domains, events like **Run Riot '26** or **Hack4Health**, "
                    "faculty coordinators, technical projects — or upload a **PDF, TXT, or DOCX** document to query it!"
                ),
                mode="greeting",
                confidence=1.0,
                sources=[],
                follow_up_suggestions=DEFAULT_SUGGESTIONS,
                latency_ms=elapsed,
            )

        # 1. Static FAQ Engine (exact + semantic match)
        if use_faq:
            faq_hit = self.faq_engine.match(query, encoder_fn=self.vector_store.encode)
            if faq_hit is not None:
                faq = faq_hit.faq
                elapsed = int((time.perf_counter() - start) * 1000)
                return ChatResponse(
                    answer=faq["answer"],
                    mode="faq",
                    confidence=faq_hit.score,
                    model="static-faq",
                    sources=[
                        SourceReference(
                            title=faq["question"],
                            source_name="faqs.json",
                            source_type="faq",
                            category=faq.get("category", "FAQ"),
                            page=None,
                            score=faq_hit.score,
                            snippet=_truncate_snippet(faq["answer"], 220),
                        )
                    ],
                    follow_up_suggestions=[
                        s for s in DEFAULT_SUGGESTIONS if s.lower() != faq["question"].lower()
                    ][:3],
                    latency_ms=elapsed,
                    note=f"Matched via Static FAQ ({faq_hit.match_type})",
                )

        # 1.5 Whole-Document Summary Mode (reads ALL chunks/pages with MMR diversity)
        summary_result = await asyncio.to_thread(self._try_document_summary, query)
        if summary_result is not None:
            summary_md, sum_sources, doc_name = summary_result
            elapsed = int((time.perf_counter() - start) * 1000)
            return ChatResponse(
                answer=summary_md,
                mode="rag",
                confidence=1.0,
                model=self.local_engine.model_name if self.local_engine else None,
                sources=sum_sources,
                follow_up_suggestions=[
                    f"What are the important dates or rules in {doc_name}?",
                    "Who are the faculty coordinators?",
                ],
                latency_ms=elapsed,
                note=f"Whole-document summary of {doc_name}",
            )

        # 2. Two-Stage RAG Retrieval (Hybrid FAISS+BM25 -> Cross-Encoder Reranker)
        source_type_hint, uploaded_only_hint = _detect_document_hints(query)
        hits = await asyncio.to_thread(
            self._retrieve_two_stage,
            query,
            k,
            source_type_hint,
            uploaded_only_hint,
        )

        # 3. Low-confidence Fallback
        if not hits:
            elapsed = int((time.perf_counter() - start) * 1000)
            return ChatResponse(
                answer=FALLBACK_ANSWER,
                mode="fallback",
                confidence=0.0,
                sources=[],
                follow_up_suggestions=DEFAULT_SUGGESTIONS,
                latency_ms=elapsed,
                note="No knowledge base chunks exceeded the relevance threshold.",
            )

        sources = _build_sources(hits)
        top_score = hits[0].score

        context_blocks: list[str] = []
        for idx, hit in enumerate(hits, start=1):
            c = hit.chunk
            page_info = f", Page {c['page']}" if c.get("page") else ""
            header = f"[Source {idx}: {c.get('title', 'Document')} | {c.get('source_type', 'website').upper()}{page_info}]"
            context_blocks.append(f"{header}\n{c.get('text', '')}")

        history_dicts = [
            {"role": h.role, "content": h.content} for h in (history or [])
        ]

        # 4. Fast Local AI Generation (default: Flan-T5-small + semantic evidence ranking)
        if self._use_local_engine and self.local_engine is not None:
            local_answer = await asyncio.to_thread(
                self.local_engine.synthesize_answer,
                query,
                [h.chunk for h in hits],
                self.vector_store.encode,
            )
            elapsed = int((time.perf_counter() - start) * 1000)
            return ChatResponse(
                answer=local_answer,
                mode="rag",
                confidence=top_score,
                model=self.local_engine.model_name,
                sources=sources,
                follow_up_suggestions=[
                    "Tell me about Hack4Health '24",
                    "What are Health-O-Tech's core domains?",
                    "Who are the faculty coordinators?",
                ],
                latency_ms=elapsed,
            )

        # Optional Ollama LLM Generation (when AI_ENGINE=ollama)
        llm_answer, llm_error = await self.llm_client.generate_grounded_answer(
            question=query,
            context_blocks=context_blocks,
            history=history_dicts,
        )

        elapsed = int((time.perf_counter() - start) * 1000)

        if llm_answer is not None:
            if INSUFFICIENT_CONTEXT_TOKEN in llm_answer.upper():
                return ChatResponse(
                    answer=FALLBACK_ANSWER,
                    mode="fallback",
                    confidence=top_score,
                    model=self.llm_client.model,
                    sources=sources[:2],
                    follow_up_suggestions=DEFAULT_SUGGESTIONS,
                    latency_ms=elapsed,
                    note="Retrieved chunks did not directly answer the question.",
                )

            return ChatResponse(
                answer=llm_answer,
                mode="rag",
                confidence=top_score,
                model=self.llm_client.model,
                sources=sources,
                follow_up_suggestions=[
                    "Tell me about Hack4Health '24",
                    "What are Health-O-Tech's core domains?",
                    "Who are the faculty coordinators?",
                ],
                latency_ms=elapsed,
            )

        # 5. Graceful degradation when Ollama isn't running: still return real RAG sources
        return ChatResponse(
            answer=_format_retrieval_only_answer(hits),
            mode="rag_no_llm",
            confidence=top_score,
            model=None,
            sources=sources,
            follow_up_suggestions=DEFAULT_SUGGESTIONS,
            latency_ms=elapsed,
            note="Showing top matching excerpts from the knowledge base.",
        )

    async def stream_answer(
        self,
        message: str,
        history: list[ChatHistoryItem] | None = None,
        use_faq: bool = True,
        top_k: int | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield SSE-friendly events so sources appear immediately and tokens stream live."""
        start = time.perf_counter()
        query = message.strip()
        k = top_k or self.settings.rag_top_k

        # Greeting shortcut
        if _GREETING_PATTERN.match(query):
            elapsed = int((time.perf_counter() - start) * 1000)
            answer = (
                "Hey! I'm the **Health-O-Tech AI Assistant**. "
                "Ask about our domains, events like **Run Riot '26** or **Hack4Health**, "
                "faculty coordinators, projects — or upload a **PDF, TXT, or DOCX**!"
            )
            yield {
                "type": "meta",
                "mode": "greeting",
                "confidence": 1.0,
                "model": None,
                "sources": [],
                "follow_up_suggestions": DEFAULT_SUGGESTIONS,
                "note": None,
            }
            yield {"type": "done", "mode": "greeting", "answer": answer, "latency_ms": elapsed}
            return

        # Static FAQ match (instant ~5ms, offloaded to thread pool)
        if use_faq:
            faq_hit = await asyncio.to_thread(
                self.faq_engine.match, query, self.vector_store.encode
            )
            if faq_hit is not None:
                faq = faq_hit.faq
                elapsed = int((time.perf_counter() - start) * 1000)
                sources = [
                    SourceReference(
                        title=faq["question"],
                        source_name="faqs.json",
                        source_type="faq",
                        category=faq.get("category", "FAQ"),
                        page=None,
                        score=faq_hit.score,
                        snippet=_truncate_snippet(faq["answer"], 220),
                    ).model_dump()
                ]
                follow_ups = [s for s in DEFAULT_SUGGESTIONS if s.lower() != faq["question"].lower()][:3]
                yield {
                    "type": "meta",
                    "mode": "faq",
                    "confidence": faq_hit.score,
                    "model": "static-faq",
                    "sources": sources,
                    "follow_up_suggestions": follow_ups,
                    "note": f"Matched via Static FAQ ({faq_hit.match_type})",
                }
                yield {"type": "done", "mode": "faq", "answer": faq["answer"], "latency_ms": elapsed}
                return

        # Check grounded RAG cache for repeated questions (invalidated when KB changes)
        cache_key = self._cache_key(query, k)
        cached = self._cache_get(cache_key)
        if cached is not None and not history:
            elapsed = int((time.perf_counter() - start) * 1000)
            yield {
                "type": "meta",
                "mode": cached["mode"],
                "confidence": cached["confidence"],
                "model": cached["model"],
                "sources": cached["sources"],
                "follow_up_suggestions": cached["follow_up_suggestions"],
                "note": cached.get("note"),
            }
            yield {
                "type": "done",
                "mode": cached["mode"],
                "answer": cached["answer"],
                "latency_ms": elapsed,
                "note": cached.get("note"),
            }
            return

        # Whole-Document Summary Mode (reads ALL chunks/pages with MMR diversity)
        summary_result = await asyncio.to_thread(self._try_document_summary, query)
        if summary_result is not None:
            summary_md, sum_sources, doc_name = summary_result
            elapsed = int((time.perf_counter() - start) * 1000)
            yield {
                "type": "meta",
                "mode": "rag",
                "confidence": 1.0,
                "model": self.local_engine.model_name if self.local_engine else None,
                "sources": [s.model_dump() for s in sum_sources],
                "follow_up_suggestions": [
                    f"What are the important dates or rules in {doc_name}?",
                    "Who are the faculty coordinators?",
                ],
                "note": f"Whole-document summary of {doc_name}",
            }
            yield {
                "type": "done",
                "mode": "rag",
                "answer": summary_md,
                "latency_ms": elapsed,
                "note": f"Whole-document summary of {doc_name}",
            }
            return

        # Two-Stage Retrieval (Hybrid FAISS+BM25 -> Cross-Encoder Reranker)
        source_type_hint, uploaded_only_hint = _detect_document_hints(query)
        hits = await asyncio.to_thread(
            self._retrieve_two_stage,
            query,
            k,
            source_type_hint,
            uploaded_only_hint,
        )

        if not hits:
            elapsed = int((time.perf_counter() - start) * 1000)
            yield {
                "type": "meta",
                "mode": "fallback",
                "confidence": 0.0,
                "model": None,
                "sources": [],
                "follow_up_suggestions": DEFAULT_SUGGESTIONS,
                "note": "No knowledge base chunks exceeded the relevance threshold.",
            }
            yield {"type": "done", "mode": "fallback", "answer": FALLBACK_ANSWER, "latency_ms": elapsed}
            return

        sources = _build_sources(hits)
        top_score = hits[0].score
        active_model = (
            self.local_engine.model_name
            if self._use_local_engine and self.local_engine is not None
            else self.llm_client.model
        )
        # Emit matched sources immediately before generation
        yield {
            "type": "meta",
            "mode": "rag",
            "confidence": top_score,
            "model": active_model,
            "sources": [s.model_dump() for s in sources],
            "follow_up_suggestions": [
                "Tell me about Hack4Health '24",
                "What are Health-O-Tech's core domains?",
                "Who are the faculty coordinators?",
            ],
            "note": None,
        }

        # Fast Local AI Engine path (runs in ~0.5–2s on any CPU, zero Ollama required)
        if self._use_local_engine and self.local_engine is not None:
            final_answer = await asyncio.to_thread(
                self.local_engine.synthesize_answer,
                query,
                [h.chunk for h in hits],
                self.vector_store.encode,
            )
            elapsed = int((time.perf_counter() - start) * 1000)
            if not history:
                self._cache_set(
                    cache_key,
                    {
                        "mode": "rag",
                        "confidence": top_score,
                        "model": active_model,
                        "sources": [s.model_dump() for s in sources],
                        "follow_up_suggestions": [
                            "Tell me about Hack4Health '24",
                            "What are Health-O-Tech's core domains?",
                            "Who are the faculty coordinators?",
                        ],
                        "answer": final_answer,
                        "note": None,
                    },
                )
            yield {
                "type": "done",
                "mode": "rag",
                "answer": final_answer,
                "latency_ms": elapsed,
                "note": None,
            }
            return

        context_blocks: list[str] = []
        for idx, hit in enumerate(hits, start=1):
            c = hit.chunk
            page_info = f", Page {c['page']}" if c.get("page") else ""
            header = f"[Source {idx}: {c.get('title', 'Document')} | {c.get('source_type', 'website').upper()}{page_info}]"
            context_blocks.append(f"{header}\n{c.get('text', '')}")

        history_dicts = [{"role": h.role, "content": h.content} for h in (history or [])]

        collected = ""
        error_msg: str | None = None
        async for token, err in self.llm_client.stream_grounded_answer(
            question=query,
            context_blocks=context_blocks,
            history=history_dicts,
        ):
            if err:
                error_msg = err
                break
            if token:
                collected += token
                # Hold back if output looks like INSUFFICIENT_CONTEXT marker prefix
                if not INSUFFICIENT_CONTEXT_TOKEN.startswith(collected.strip().upper()):
                    yield {"type": "token", "text": token}

        elapsed = int((time.perf_counter() - start) * 1000)

        if error_msg and not collected.strip():
            fallback_rag = _format_retrieval_only_answer(hits)
            yield {
                "type": "done",
                "mode": "rag_no_llm",
                "answer": fallback_rag,
                "latency_ms": elapsed,
                "note": "Showing top matching excerpts from the knowledge base.",
            }
            return

        if INSUFFICIENT_CONTEXT_TOKEN in collected.upper():
            yield {
                "type": "done",
                "mode": "fallback",
                "answer": FALLBACK_ANSWER,
                "latency_ms": elapsed,
                "note": "Retrieved chunks did not directly answer the question.",
            }
            return

        final_answer = collected.strip()
        if not history:
            self._cache_set(
                cache_key,
                {
                    "mode": "rag",
                    "confidence": top_score,
                    "model": self.llm_client.model,
                    "sources": [s.model_dump() for s in sources],
                    "follow_up_suggestions": [
                        "Tell me about Hack4Health '24",
                        "What are Health-O-Tech's core domains?",
                        "Who are the faculty coordinators?",
                    ],
                    "answer": final_answer,
                    "note": None,
                },
            )
        yield {
            "type": "done",
            "mode": "rag",
            "answer": final_answer,
            "latency_ms": elapsed,
            "note": None,
        }
