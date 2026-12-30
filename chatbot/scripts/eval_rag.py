"""Formal IR & RAG Evaluation Suite for Health-O-Tech Hybrid AI Chatbot.

Compares Stage-1 Hybrid (FAISS + BM25) against Stage-2 Cross-Encoder Reranking
on Recall@1, Recall@3, MRR, FAQ Routing Accuracy, Fallback Refusal Accuracy,
and end-to-end latency.
"""

from __future__ import annotations

import asyncio
import sys
import time
from pathlib import Path

CHATBOT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CHATBOT_ROOT))

from app.config import settings  # noqa: E402
from app.faq_engine import FaqEngine  # noqa: E402
from app.llm_client import OllamaClient  # noqa: E402
from app.local_engine import LocalFlanEngine  # noqa: E402
from app.rag_pipeline import HybridChatbotPipeline  # noqa: E402
from app.reranker import CrossEncoderReranker  # noqa: E402
from app.vector_store import VectorStore  # noqa: E402

# (query, expected_mode, expected_source_substring_or_None)
RAG_EVAL_CASES = [
    ("Tell me about Run Riot '26", "rag", "RUN RIOT"),
    ("When and where was Hack4Health 24 held?", "rag", "HACK4HEALTH"),
    ("Who was the chief guest at PULSE 1.0?", "rag", "PULSE 1.0"),
    ("Which hospital collaborated for World Cancer Day 2026?", "rag", "WALL OF HOPE"),
    ("Tell me about Dr. Abha Trivedi's research and program chair role", "rag", "Abha Trivedi"),
    ("What are Dr. Ashok Patel's research focus areas?", "rag", "Ashok Patel"),
    ("What happened at CardioQuest 2023?", "rag", "CARDIOQUEST"),
    ("What was the theme of World Mental Health Day REVIVE?", "rag", "REVIVE"),
    ("What is GenesisX AdVITya 24?", "rag", "GENESISX"),
    ("What is PulseGuard IoT Telemetry Node?", "rag", "PulseGuard"),
    ("Which hospitals participated in National Doctor's Day 2023?", "rag", "DOCTOR'S DAY"),
    ("Tell me about the DigiQure speaker session", "rag", "WORLD HEALTH DAY '23"),
]

FAQ_EVAL_CASES = [
    "What is Health-O-Tech?",
    "Do I need prior biology experience to join?",
    "Is a medical background needed to be part of HOT?",
    "How can I contact Health-O-Tech on Instagram?",
    "How do I submit a project to the website?",
]

OOS_EVAL_CASES = [
    "What is the recipe for chocolate lava cake with salted caramel?",
    "Who won the FIFA World Cup in 2018?",
    "How do I fix a leaking car radiator?",
]


def _score_hits(hits, expected_substr: str) -> tuple[int, int, float]:
    needle = expected_substr.lower()
    for rank, h in enumerate(hits, start=1):
        hay = f"{h.chunk.get('title', '')} {h.chunk.get('text', '')}".lower()
        if needle in hay:
            return (1 if rank == 1 else 0, 1 if rank <= 3 else 0, 1.0 / rank)
    return (0, 0, 0.0)


def main() -> int:
    vs = VectorStore(settings)
    vs.initialize(force_rebuild=False)
    fe = FaqEngine(settings.faqs_path, settings.faq_similarity_threshold)
    fe.load()
    fe.build_embeddings(vs.encode)

    reranker = CrossEncoderReranker(settings)
    reranker.load()
    local_eng = LocalFlanEngine(settings)
    local_eng.load()
    pipe = HybridChatbotPipeline(settings, fe, vs, OllamaClient(settings), local_eng, reranker)

    print("=== 1. RETRIEVAL BENCHMARK: Stage-1 Hybrid vs Stage-2 Cross-Encoder ===")
    s1_r1 = s1_r3 = 0
    s2_r1 = s2_r3 = 0
    s1_mrr = s2_mrr = 0.0

    for query, _mode, expected in RAG_EVAL_CASES:
        cands = vs.search(query, top_k=settings.reranker_candidates, min_score=settings.rag_min_score)
        reranked = reranker.rerank(query, cands, top_k=3)
        a1, a3, am = _score_hits(cands[:3], expected)
        b1, b3, bm = _score_hits(reranked, expected)
        s1_r1 += a1
        s1_r3 += a3
        s1_mrr += am
        s2_r1 += b1
        s2_r3 += b3
        s2_mrr += bm
        flag = "OK" if b1 else ("top3" if b3 else "MISS")
        print(f"  [{flag:4s}] S1_rank={0 if am == 0 else int(round(1/am))} -> S2_rank={0 if bm == 0 else int(round(1/bm))} | {query}")

    n = len(RAG_EVAL_CASES)
    print(f"\n  Stage-1 (FAISS+BM25) : Recall@1={s1_r1}/{n} ({s1_r1/n*100:.0f}%) | Recall@3={s1_r3}/{n} ({s1_r3/n*100:.0f}%) | MRR={s1_mrr/n:.3f}")
    print(f"  Stage-2 (+Reranker)  : Recall@1={s2_r1}/{n} ({s2_r1/n*100:.0f}%) | Recall@3={s2_r3}/{n} ({s2_r3/n*100:.0f}%) | MRR={s2_mrr/n:.3f}")

    print("\n=== 2. END-TO-END ROUTING & LATENCY ===")
    faq_ok = 0
    for q in FAQ_EVAL_CASES:
        res = asyncio.run(pipe.answer(q))
        ok = res.mode == "faq"
        faq_ok += int(ok)
        print(f"  [{'PASS' if ok else 'FAIL'}] FAQ ({res.latency_ms:4d} ms, mode={res.mode}): {q}")

    oos_ok = 0
    for q in OOS_EVAL_CASES:
        res = asyncio.run(pipe.answer(q))
        ok = res.mode == "fallback"
        oos_ok += int(ok)
        print(f"  [{'PASS' if ok else 'FAIL'}] OOS ({res.latency_ms:4d} ms, mode={res.mode}): {q}")

    rag_latencies = []
    for q, _mode, _exp in RAG_EVAL_CASES[:4]:
        t0 = time.perf_counter()
        res = asyncio.run(pipe.answer(q))
        ms = int((time.perf_counter() - t0) * 1000)
        rag_latencies.append(ms)
        print(f"  [RAG ] ({ms:4d} ms, mode={res.mode}, conf={res.confidence:.2f}): {q}")

    avg_rag = sum(rag_latencies) / max(len(rag_latencies), 1)
    print("\n=== 3. SUMMARY ===")
    print(f"  FAQ Accuracy      : {faq_ok}/{len(FAQ_EVAL_CASES)} ({faq_ok/len(FAQ_EVAL_CASES)*100:.0f}%)")
    print(f"  Fallback Refusal  : {oos_ok}/{len(OOS_EVAL_CASES)} ({oos_ok/len(OOS_EVAL_CASES)*100:.0f}%)")
    print(f"  Avg RAG Latency   : {avg_rag:.0f} ms")
    print(f"  Reranker Active   : {reranker.ready}")

    passed = (s2_r3 == n) and (faq_ok == len(FAQ_EVAL_CASES)) and (oos_ok == len(OOS_EVAL_CASES))
    return 0 if passed else 1


if __name__ == "__main__":
    raise SystemExit(main())
