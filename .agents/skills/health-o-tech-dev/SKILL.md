---
name: health-o-tech-dev
description: >-
  Development, Soft Neo-Brutalist design system, animation, and Hybrid AI Chatbot guidelines
  for the Health-O-Tech (HOT) health informatics club website at VIT Bhopal University.
---

# Health-O-Tech Website Development Guide

## 1. Tech Stack & Architecture
- **Frontend**: React 19 + Vite 8 + React Router DOM v7
- **Styling**: Tailwind CSS v4 (`@tailwindcss/vite`) with Soft Neo-Brutalist tokens in `src/neobrutalism.css`
- **Animations**: Framer Motion
- **Icons**: Lucide React
- **Routes**: `/` (Home), `/projects` (Technical Projects), `/faculty` (Faculty Coordinators), `/team` (Team Cards & Hierarchy), `*` (404)
- **Team Data**: Optional Google Apps Script Web App (`gas/TeamFolderAPI.gs`) via `VITE_GOOGLE_SHEETS_API_URL` with local demo fallback in `src/lib/teamData.js`
- **Hybrid AI Chatbot**: FastAPI backend (`chatbot/`) with Static FAQ, FAISS + BM25 Hybrid Retrieval, Cross-Encoder Reranking (`ms-marco-MiniLM-L-6-v2`), `google/flan-t5-small` + MMR Whole-Document Summarizer, optional Ollama (`AI_ENGINE=ollama`), and React floating widget (`src/components/chatbot/ChatbotWidget.jsx`)

## 2. Soft Neo-Brutalist Design System (`src/neobrutalism.css`)
- **Canvas**: `--bg: #F3FAF7` (Clinical Mint)
- **Cards**: `#FFFFFF` with `2px solid #141414` borders and hard offset drop shadows (`4px 4px 0px #141414`)
- **Accents**: `--accent-mint: #2EE59D`, `--accent-lavender: #C4B5FD`, `--accent-sky: #60A5FA`, `--accent-amber: #FDE047`, `--accent-rose: #FDA4AF`
- **Typography**: `Plus Jakarta Sans` (`.font-display` headings) and `Inter` (`.font-sans-body` body)
- **Primitives**: `.nb-card`, `.nb-card-sm`, `.nb-pill`, `.nb-badge`, `.nb-icon-circle`, `.nb-interactive`, `.nb-interactive-sm`, `.nb-input`

## 3. Framer Motion Rules
- **Do NOT** mix Tailwind `transition-all` with Framer Motion `transform`, `opacity`, or `layout` animations.
- Use unified parent container `staggerChildren` with a single `whileInView` trigger instead of nested observers.
- Use `<AnimatePresence mode="popLayout">` on filterable card grids (no artificial index delays).
- Never mutate closure flags inside `setState(prev => ...)` updaters (breaks under React `StrictMode`).

## 4. Verification Commands
```powershell
npm run lint                                                    # Frontend ESLint (ignores chatbot/)
npm run build                                                   # Production Vite build
chatbot\.venv\Scripts\python.exe chatbot\scripts\test_chatbot.py # 25-check backend end-to-end suite
chatbot\.venv\Scripts\python.exe chatbot\scripts\eval_rag.py     # Formal IR evaluation benchmark
```
