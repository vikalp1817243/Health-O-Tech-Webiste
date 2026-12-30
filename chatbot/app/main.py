"""FastAPI application entry point for the Health-O-Tech Hybrid AI Chatbot."""

from __future__ import annotations

import json
import logging
import uuid
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, HTTPException, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse

from .config import settings
from .document_loader import (
    SUPPORTED_EXTENSIONS,
    DocumentParseError,
    load_and_chunk_document,
    sanitize_filename,
)
from .faq_engine import FaqEngine
from .llm_client import OllamaClient
from .local_engine import LocalFlanEngine
from .rag_pipeline import HybridChatbotPipeline
from .reranker import CrossEncoderReranker
from .schemas import (
    ChatRequest,
    ChatResponse,
    DocumentDeleteResponse,
    DocumentInfo,
    DocumentListResponse,
    DocumentUploadResponse,
    FaqItem,
    FaqListResponse,
    HealthResponse,
    RebuildResponse,
)
from .vector_store import VectorStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger(__name__)

faq_engine = FaqEngine(
    faqs_path=settings.faqs_path,
    similarity_threshold=settings.faq_similarity_threshold,
)
vector_store = VectorStore(settings)
llm_client = OllamaClient(settings)
local_engine = LocalFlanEngine(settings)
reranker = CrossEncoderReranker(settings)
pipeline = HybridChatbotPipeline(
    settings=settings,
    faq_engine=faq_engine,
    vector_store=vector_store,
    llm_client=llm_client,
    local_engine=local_engine,
    reranker=reranker,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    settings.ensure_dirs()
    faq_count = faq_engine.load()
    stats = vector_store.initialize(force_rebuild=False)
    faq_engine.build_embeddings(vector_store.encode)
    if settings.reranker_enabled:
        reranker.load()
    if settings.ai_engine != "ollama":
        local_engine.load()
    logger.info(
        "Chatbot ready (engine=%s, reranker=%s): %d FAQs, %d total FAISS chunks (%d website, %d docs)",
        settings.ai_engine,
        "on" if reranker.ready else "off",
        faq_count,
        stats["total_chunks"],
        stats["website_chunks"],
        stats["document_chunks"],
    )
    yield


app = FastAPI(
    title="Health-O-Tech Hybrid AI Chatbot API",
    description="Hybrid Static FAQ + FAISS Vector RAG + Local Ollama LLM backend for Health-O-Tech (VIT Bhopal).",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=False,
    allow_methods=["GET", "POST", "DELETE", "OPTIONS"],
    allow_headers=["*"],
)


@app.get("/api/health", response_model=HealthResponse)
async def health_check() -> HealthResponse:
    embedding_ready = vector_store.encoder_ready
    if settings.ai_engine != "ollama":
        local_status = local_engine.status()
        status = "ok" if (embedding_ready and local_status.available) else "degraded"
        return HealthResponse(
            status=status,
            embedding_model=settings.embedding_model,
            embedding_ready=embedding_ready,
            faq_count=len(faq_engine.faqs),
            total_chunks=vector_store.total_chunks,
            website_chunks=vector_store.website_chunks_count,
            uploaded_documents=len(vector_store.documents),
            ollama_available=local_status.available,
            ollama_model=settings.local_llm_model,
            ollama_model_installed=local_status.model_installed,
            available_ollama_models=local_status.models,
        )

    ollama_status = await llm_client.check_status()
    status = "ok" if (embedding_ready and ollama_status.available and ollama_status.model_installed) else "degraded"
    return HealthResponse(
        status=status,
        embedding_model=settings.embedding_model,
        embedding_ready=embedding_ready,
        faq_count=len(faq_engine.faqs),
        total_chunks=vector_store.total_chunks,
        website_chunks=vector_store.website_chunks_count,
        uploaded_documents=len(vector_store.documents),
        ollama_available=ollama_status.available,
        ollama_model=settings.ollama_model,
        ollama_model_installed=ollama_status.model_installed,
        available_ollama_models=ollama_status.models,
    )


@app.get("/api/faq", response_model=FaqListResponse)
async def list_faqs() -> FaqListResponse:
    items = [FaqItem(**item) for item in faq_engine.faqs]
    return FaqListResponse(faqs=items, total=len(items))


@app.post("/api/chat", response_model=ChatResponse)
async def chat(request: ChatRequest) -> ChatResponse:
    try:
        return await pipeline.answer(
            message=request.message,
            history=request.history,
            use_faq=request.use_faq,
            top_k=request.top_k,
        )
    except Exception as exc:
        logger.exception("Error handling chat request")
        raise HTTPException(status_code=500, detail=f"Chat processing failed: {exc}") from exc


@app.post("/api/chat/stream")
async def chat_stream(request: ChatRequest) -> StreamingResponse:
    async def event_generator():
        try:
            async for event in pipeline.stream_answer(
                message=request.message,
                history=request.history,
                use_faq=request.use_faq,
                top_k=request.top_k,
            ):
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as exc:
            logger.exception("Error in streaming chat")
            err_payload = {"type": "error", "detail": str(exc)}
            yield f"data: {json.dumps(err_payload)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/documents", response_model=DocumentListResponse)
async def list_documents() -> DocumentListResponse:
    docs = [DocumentInfo(**{k: d[k] for k in DocumentInfo.model_fields}) for d in vector_store.documents]
    return DocumentListResponse(
        documents=docs,
        total_documents=len(docs),
        total_uploaded_chunks=sum(d.chunk_count for d in docs),
        total_index_chunks=vector_store.total_chunks,
    )


@app.post("/api/documents/upload", response_model=DocumentUploadResponse)
async def upload_document(file: UploadFile = File(...)) -> DocumentUploadResponse:
    if not file.filename:
        raise HTTPException(status_code=400, detail="No filename provided.")

    clean_name = sanitize_filename(file.filename)
    ext = Path(clean_name).suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext or 'unknown'}'. Upload a PDF, TXT, or DOCX file.",
        )

    content = await file.read()
    if not content:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(content) > settings.max_upload_bytes:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds the {settings.max_upload_mb} MB limit.",
        )

    stored_filename = f"{uuid.uuid4().hex[:8]}_{clean_name}"
    dest_path = settings.docs_dir / stored_filename
    dest_path.write_bytes(content)

    try:
        raw_chunks = load_and_chunk_document(
            dest_path,
            chunk_size=settings.chunk_size,
            chunk_overlap=settings.chunk_overlap,
        )
    except DocumentParseError as exc:
        dest_path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except Exception as exc:
        dest_path.unlink(missing_ok=True)
        logger.exception("Unexpected error parsing %s", clean_name)
        raise HTTPException(status_code=500, detail=f"Failed to parse document: {exc}") from exc

    doc_record = vector_store.add_uploaded_document(
        original_filename=clean_name,
        stored_filename=stored_filename,
        file_type=ext.lstrip("."),
        size_bytes=len(content),
        raw_chunks=raw_chunks,
    )

    doc_info = DocumentInfo(**{k: doc_record[k] for k in DocumentInfo.model_fields})
    return DocumentUploadResponse(
        success=True,
        message=f"Indexed '{clean_name}' ({doc_info.chunk_count} chunks) into the RAG knowledge base.",
        document=doc_info,
    )


@app.delete("/api/documents/{doc_id}", response_model=DocumentDeleteResponse)
async def delete_document(doc_id: str) -> DocumentDeleteResponse:
    deleted = vector_store.delete_document(doc_id)
    if deleted is None:
        raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found.")

    return DocumentDeleteResponse(
        success=True,
        message=f"Removed '{deleted['filename']}' and rebuilt the search index.",
        deleted_doc_id=doc_id,
        total_index_chunks=vector_store.total_chunks,
    )


@app.post("/api/kb/rebuild", response_model=RebuildResponse)
async def rebuild_knowledge_base() -> RebuildResponse:
    faq_engine.load()
    stats = vector_store.rebuild_all()
    faq_engine.build_embeddings(vector_store.encode)
    return RebuildResponse(
        success=True,
        message="Knowledge base and FAISS vector index rebuilt successfully.",
        website_chunks=stats["website_chunks"],
        document_chunks=stats["document_chunks"],
        total_chunks=stats["total_chunks"],
    )
