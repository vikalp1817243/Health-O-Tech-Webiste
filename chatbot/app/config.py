"""Centralized configuration for the Health-O-Tech Hybrid AI Chatbot backend."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

CHATBOT_ROOT = Path(__file__).resolve().parent.parent
PROJECT_ROOT = CHATBOT_ROOT.parent

load_dotenv(CHATBOT_ROOT / ".env")


def _get_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return float(raw)
    except ValueError:
        return default


def _get_int(name: str, default: int) -> int:
    raw = os.getenv(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        return int(raw)
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    chatbot_root: Path = CHATBOT_ROOT
    project_root: Path = PROJECT_ROOT
    kb_dir: Path = CHATBOT_ROOT / "knowledge_base"
    docs_dir: Path = CHATBOT_ROOT / "knowledge_base" / "docs"
    faqs_path: Path = CHATBOT_ROOT / "knowledge_base" / "faqs.json"
    website_kb_path: Path = CHATBOT_ROOT / "knowledge_base" / "website_kb.json"
    storage_dir: Path = CHATBOT_ROOT / "storage"
    faiss_index_path: Path = CHATBOT_ROOT / "storage" / "faiss.index"
    chunks_meta_path: Path = CHATBOT_ROOT / "storage" / "chunks.json"
    documents_registry_path: Path = CHATBOT_ROOT / "storage" / "documents.json"

    # AI generation engine: "local" (fast Flan-T5-small + semantic RAG, works on any CPU)
    # or "ollama" (optional local Ollama server for larger GPU setups)
    ai_engine: str = os.getenv("AI_ENGINE", "local").strip().lower()
    local_llm_model: str = os.getenv("LOCAL_LLM_MODEL", "google/flan-t5-small").strip()

    ollama_base_url: str = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
    ollama_model: str = os.getenv("OLLAMA_MODEL", "qwen2.5:1.5b").strip()
    ollama_timeout_seconds: float = _get_float("OLLAMA_TIMEOUT_SECONDS", 120.0)
    ollama_keep_alive: str = os.getenv("OLLAMA_KEEP_ALIVE", "30m").strip()
    ollama_num_ctx: int = _get_int("OLLAMA_NUM_CTX", 1536)
    ollama_num_predict: int = _get_int("OLLAMA_NUM_PREDICT", 180)

    embedding_model: str = os.getenv(
        "EMBEDDING_MODEL", "sentence-transformers/all-MiniLM-L6-v2"
    ).strip()

    faq_similarity_threshold: float = _get_float("FAQ_SIMILARITY_THRESHOLD", 0.50)
    rag_min_score: float = _get_float("RAG_MIN_SCORE", 0.25)
    rag_top_k: int = _get_int("RAG_TOP_K", 3)

    # Stage-2 Cross-Encoder reranker (two-stage production RAG)
    reranker_enabled: bool = os.getenv("RERANKER_ENABLED", "true").strip().lower() in ("1", "true", "yes", "on")
    reranker_model: str = os.getenv(
        "RERANKER_MODEL", "cross-encoder/ms-marco-MiniLM-L-6-v2"
    ).strip()
    reranker_candidates: int = _get_int("RERANKER_CANDIDATES", 12)

    chunk_size: int = _get_int("CHUNK_SIZE", 600)
    chunk_overlap: int = _get_int("CHUNK_OVERLAP", 120)
    max_upload_mb: int = _get_int("MAX_UPLOAD_MB", 15)

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024

    @property
    def cors_origins(self) -> list[str]:
        raw = os.getenv(
            "CORS_ORIGINS",
            "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
        )
        return [origin.strip() for origin in raw.split(",") if origin.strip()]

    def ensure_dirs(self) -> None:
        self.kb_dir.mkdir(parents=True, exist_ok=True)
        self.docs_dir.mkdir(parents=True, exist_ok=True)
        self.storage_dir.mkdir(parents=True, exist_ok=True)


settings = Settings()
