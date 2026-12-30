"""Pydantic request and response schemas for the chatbot API."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class ChatHistoryItem(BaseModel):
    role: Literal["user", "assistant"]
    content: str = Field(min_length=1, max_length=2000)


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=1500)
    history: list[ChatHistoryItem] = Field(default_factory=list, max_length=10)
    use_faq: bool = True
    top_k: int | None = Field(default=None, ge=1, le=10)


class SourceReference(BaseModel):
    title: str
    source_name: str
    source_type: Literal["faq", "website", "pdf", "docx", "txt"]
    category: str = "General"
    page: int | None = None
    score: float = Field(ge=0.0, le=1.0)
    snippet: str


class ChatResponse(BaseModel):
    answer: str
    mode: Literal["faq", "rag", "rag_no_llm", "fallback", "greeting"]
    confidence: float = Field(ge=0.0, le=1.0)
    model: str | None = None
    sources: list[SourceReference] = Field(default_factory=list)
    follow_up_suggestions: list[str] = Field(default_factory=list)
    latency_ms: int = 0
    note: str | None = None


class DocumentInfo(BaseModel):
    doc_id: str
    filename: str
    file_type: Literal["pdf", "docx", "txt"]
    chunk_count: int
    size_bytes: int
    uploaded_at: str
    is_bundled: bool = False


class DocumentListResponse(BaseModel):
    documents: list[DocumentInfo]
    total_documents: int
    total_uploaded_chunks: int
    total_index_chunks: int


class DocumentUploadResponse(BaseModel):
    success: bool
    message: str
    document: DocumentInfo


class DocumentDeleteResponse(BaseModel):
    success: bool
    message: str
    deleted_doc_id: str
    total_index_chunks: int


class FaqItem(BaseModel):
    id: str
    category: str
    question: str
    answer: str
    alternate_questions: list[str] = Field(default_factory=list)


class FaqListResponse(BaseModel):
    faqs: list[FaqItem]
    total: int


class HealthResponse(BaseModel):
    status: Literal["ok", "degraded"]
    embedding_model: str
    embedding_ready: bool
    faq_count: int
    total_chunks: int
    website_chunks: int
    uploaded_documents: int
    ollama_available: bool
    ollama_model: str
    ollama_model_installed: bool
    available_ollama_models: list[str] = Field(default_factory=list)


class RebuildResponse(BaseModel):
    success: bool
    message: str
    website_chunks: int
    document_chunks: int
    total_chunks: int
