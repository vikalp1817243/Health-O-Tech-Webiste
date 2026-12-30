# Health-O-Tech Hybrid AI Chatbot — Setup Guide

A completely free, open-source, locally running **Hybrid AI Chatbot** integrated with the Health-O-Tech website. No paid API keys are required.

## Architecture

1. **Static FAQ Engine** ([faq_engine.py](app/faq_engine.py)): Normalized exact + semantic embedding lookup against `knowledge_base/faqs.json` for fast answers to common club questions.
2. **Vector RAG Pipeline** ([vector_store.py](app/vector_store.py), [document_loader.py](app/document_loader.py)):
   - Embeddings: `sentence-transformers/all-MiniLM-L6-v2` (local CPU, 384-dim, ~90 MB)
   - Vector Store: **FAISS** (`IndexFlatIP` cosine similarity) persisted under `chatbot/storage/`
   - Knowledge Base: Website content (about, domains, 11 real events, milestones, faculty coordinators, technical projects, club structure, contact info) + uploaded **PDF, TXT, DOCX** files
3. **Fast Local AI Generator (Default — works on ANY device!)** ([local_engine.py](app/local_engine.py)):
   - Runs **`google/flan-t5-small`** (~294 MB, Apache 2.0) **directly inside Python** on CPU — **no Ollama app or GPU needed!**
   - Combines a fast generated summary lead with **embedding-ranked grounded evidence** so answers stay crisp, factual, and citation-backed (`[Source N]`) in **~1–2 seconds**.
   - *(Optional: Set `AI_ENGINE=ollama` in `chatbot/.env` if you run an external Ollama server on a GPU machine.)*
4. **Fallback & Graceful Degradation**:
   - Returns an honest fallback message when no retrieved chunk meets `RAG_MIN_SCORE` or when the LLM signals insufficient context.
   - If Ollama is stopped, the API still returns top matching RAG excerpts and sources (`mode: "rag_no_llm"`) instead of crashing.
5. **Frontend Widget**: Soft Neo-Brutalist floating chat UI ([ChatbotWidget.jsx](../src/components/chatbot/ChatbotWidget.jsx)) with **Chat** & **Docs** tabs, expandable source cards, and live status badge.

---

## 1. Prerequisites

- **Python 3.11 or 3.12** (or `uv`)
- **Node.js 18+** (already installed for the website)
- **Ollama** (free, local LLM runtime): https://ollama.com/download

---

## 2. Install Backend Dependencies

From the project root (`Club/`):

```powershell
# Using uv (recommended, fastest):
uv venv chatbot\.venv --python 3.12
uv pip install --python chatbot\.venv\Scripts\python.exe torch --index-url https://download.pytorch.org/whl/cpu
uv pip install --python chatbot\.venv\Scripts\python.exe -r chatbot\requirements.txt
```

Or with standard `python` / `pip`:

```powershell
python -m venv chatbot\.venv
chatbot\.venv\Scripts\Activate.ps1
pip install torch --index-url https://download.pytorch.org/whl/cpu
pip install -r chatbot\requirements.txt
```

> **Tip:** Installing CPU-only `torch` keeps the download around ~200 MB instead of ~2.5 GB.

---

## 3. Install Ollama & Pull a Lightweight Local Model

1. Download & install Ollama from https://ollama.com/download
2. Pull the default model (recommended for CPU / 6–8 GB RAM laptops):
   ```powershell
   ollama pull qwen2.5:1.5b
   ```
   *(Alternatives: `llama3.2:1b` or `gemma3:1b` — just update `OLLAMA_MODEL` in `chatbot/.env`.)*
3. Ensure Ollama is running (`ollama serve` starts automatically with the desktop app on `http://127.0.0.1:11434`).

---

## 4. Build the Website Knowledge Base

Whenever you update website content (`src/lib/eventsData.js`, `facultyData.js`, `projectsData.js`, etc.):

```powershell
chatbot\.venv\Scripts\python.exe chatbot\scripts\build_kb.py
```

This refreshes `chatbot/knowledge_base/website_kb.json`. The FAISS index auto-builds on server startup, or you can click **Rebuild** inside the chatbot's **Docs** tab.

---

## 5. Run the Backend & Frontend

**Terminal 1 — FastAPI backend (port 8000):**
```powershell
chatbot\.venv\Scripts\uvicorn.exe app.main:app --app-dir chatbot --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — React frontend (port 5173):**
```powershell
npm run dev
```

Open `http://localhost:5173` and click **Ask AI** in the bottom-left corner.

---

## 6. Run Automated Tests

```powershell
chatbot\.venv\Scripts\python.exe chatbot\scripts\test_chatbot.py
```

---

## 7. API Endpoints

| Method | Endpoint | Description |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Status of embeddings, FAISS chunks, FAQs, and Ollama model |
| `GET` | `/api/faq` | List static FAQ entries |
| `POST` | `/api/chat` | Hybrid FAQ + FAISS RAG + Ollama chat endpoint |
| `GET` | `/api/documents` | List built-in and uploaded documents |
| `POST` | `/api/documents/upload` | Upload & index a `.pdf`, `.txt`, or `.docx` (max 15 MB) |
| `DELETE` | `/api/documents/{doc_id}` | Delete an uploaded document and rebuild FAISS index |
| `POST` | `/api/kb/rebuild` | Re-parse `website_kb.json` + docs and rebuild FAISS index |

Interactive API docs are available at `http://127.0.0.1:8000/docs`.

---

## 8. Optional Configuration (`chatbot/.env`)

Copy `chatbot/.env.example` to `chatbot/.env` to customize:
- `OLLAMA_BASE_URL` (default `http://127.0.0.1:11434`)
- `OLLAMA_MODEL` (default `qwen2.5:1.5b`)
- `EMBEDDING_MODEL` (default `sentence-transformers/all-MiniLM-L6-v2`)
- `FAQ_SIMILARITY_THRESHOLD` (default `0.50`)
- `RAG_MIN_SCORE` (default `0.25`)
- `RAG_TOP_K` (default `5`)
- `CHUNK_SIZE` / `CHUNK_OVERLAP` (default `600` / `120`)
- `MAX_UPLOAD_MB` (default `15`)
- `CORS_ORIGINS`

On the frontend, you can optionally set `VITE_CHATBOT_API_URL` in `.env` (defaults to `http://127.0.0.1:8000`).

---

## 9. Optional Upgrades & Deployment

- **OCR for scanned PDFs:** Automatic OCR kicks in if you install **Tesseract-OCR** on your system plus:
  ```powershell
  pip install pytesseract pdf2image
  ```
- **Live Google Sheets team roster in KB:** Set `VITE_GOOGLE_SHEETS_API_URL` in the root `.env` and re-run `build_kb.py` (only public name/role/department fields are indexed).
- **Formal RAG evaluation benchmark:**
  ```powershell
  chatbot\.venv\Scripts\python.exe chatbot\scripts\eval_rag.py
  ```
- **Docker deployment (Render / Railway / HF Spaces / VPS):**
  ```powershell
  docker build -t hot-chatbot ./chatbot
  docker run -p 8000:8000 hot-chatbot
  ```
  Then point `VITE_CHATBOT_API_URL` on your static frontend host (Vercel / Netlify) to your deployed backend URL and add your frontend domain to `CORS_ORIGINS`.
