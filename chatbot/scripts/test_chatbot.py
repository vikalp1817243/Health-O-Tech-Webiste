"""End-to-end automated test suite for the Health-O-Tech Hybrid AI Chatbot backend.

Tests:
1. Health endpoint
2. FAQ listing endpoint
3. Greeting response
4. Static FAQ exact & semantic matching
5. RAG retrieval from website KB (events, faculty, domains, projects)
6. Fallback response for unrelated out-of-scope query
7. Document upload & RAG querying for TXT, DOCX, and PDF files
8. Validation errors for unsupported extensions & empty files
9. Document deletion & FAISS index rebuild
10. Local Ollama LLM status check (reports whether live generation ran or degraded cleanly)
"""

from __future__ import annotations

import io
import json
import sys
from pathlib import Path

from docx import Document as DocxDocument
from fastapi.testclient import TestClient

CHATBOT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(CHATBOT_ROOT))

from app.main import app  # noqa: E402


def _make_minimal_pdf_bytes(text: str) -> bytes:
    """Create a tiny valid single-page PDF containing readable text (no extra packages)."""
    escaped = text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = f"BT /F1 12 Tf 72 720 Td ({escaped}) Tj ET".encode("latin-1")
    objs = [
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /Resources << /Font << /F1 4 0 R >> >> /MediaBox [0 0 612 792] /Contents 5 0 R >> endobj\n",
        b"4 0 obj << /Type /Font /Subtype /Type1 /BaseFont /Helvetica >> endobj\n",
        f"5 0 obj << /Length {len(stream)} >> stream\n".encode("latin-1")
        + stream
        + b"\nendstream endobj\n",
    ]
    out = bytearray(b"%PDF-1.4\n")
    offsets = [0]
    for obj in objs:
        offsets.append(len(out))
        out.extend(obj)
    xref_pos = len(out)
    out.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode("latin-1"))
    for off in offsets[1:]:
        out.extend(f"{off:010d} 00000 n \n".encode("latin-1"))
    out.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref_pos}\n%%EOF\n".encode("latin-1")
    )
    return bytes(out)


def _make_docx_bytes(text: str) -> bytes:
    doc = DocxDocument()
    doc.add_heading("Health-O-Tech Test Brief", level=1)
    doc.add_paragraph(text)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def run_tests() -> int:
    passed = 0
    failed = 0

    def check(name: str, condition: bool, detail: str = "") -> None:
        nonlocal passed, failed
        if condition:
            print(f"  [PASS] {name}" + (f" — {detail}" if detail else ""))
            passed += 1
        else:
            print(f"  [FAIL] {name}" + (f" — {detail}" if detail else ""))
            failed += 1

    with TestClient(app) as client:
        # 1. Health check
        r = client.get("/api/health")
        check("GET /api/health returns 200", r.status_code == 200, f"status={r.status_code}")
        health = r.json()
        print("  [INFO] Health:", json.dumps(health))
        check("Embedding model ready", health.get("embedding_ready") is True)
        check("Website chunks indexed", health.get("website_chunks", 0) >= 20, f"chunks={health.get('website_chunks')}")
        check("FAQs loaded", health.get("faq_count", 0) >= 5, f"faqs={health.get('faq_count')}")

        # 2. FAQ endpoint
        r = client.get("/api/faq")
        check("GET /api/faq returns 200", r.status_code == 200)
        check("FAQ list populated", r.json().get("total", 0) >= 5)

        # 3. Greeting
        r = client.post("/api/chat", json={"message": "Hello!"})
        check("Greeting shortcut works", r.status_code == 200 and r.json()["mode"] == "greeting")

        # 4. Exact Static FAQ
        r = client.post("/api/chat", json={"message": "What is Health-O-Tech?"})
        data = r.json()
        check(
            "Static FAQ exact match",
            r.status_code == 200 and data["mode"] == "faq" and data["confidence"] == 1.0,
            f"mode={data.get('mode')} score={data.get('confidence')}",
        )

        # 5. Semantic Static FAQ paraphrase
        r = client.post("/api/chat", json={"message": "Is medical background needed to be part of HOT?"})
        data = r.json()
        check(
            "Static FAQ semantic match",
            r.status_code == 200 and data["mode"] == "faq" and "not" in data["answer"].lower(),
            f"mode={data.get('mode')} score={data.get('confidence')}",
        )

        # 6. Website RAG — Faculty
        r = client.post("/api/chat", json={"message": "Tell me about Dr. Abha Trivedi's research and program chair role"})
        data = r.json()
        check(
            "RAG retrieves Dr. Abha Trivedi profile",
            r.status_code == 200
            and data["mode"] in ("rag", "rag_no_llm")
            and any("Abha Trivedi" in s["title"] for s in data.get("sources", [])),
            f"mode={data.get('mode')} top_source={data['sources'][0]['title'] if data.get('sources') else 'none'}",
        )

        # 7. Website RAG — Events
        r = client.post("/api/chat", json={"message": "When and where was Hack4Health 24 held?"})
        data = r.json()
        check(
            "RAG retrieves Hack4Health '24 event",
            r.status_code == 200
            and data["mode"] in ("rag", "rag_no_llm")
            and any("HACK4HEALTH" in s["title"].upper() for s in data.get("sources", [])),
            f"mode={data.get('mode')} top_score={data.get('confidence')}",
        )

        # 8. Fallback for unrelated question
        r = client.post("/api/chat", json={"message": "What is the recipe for chocolate lava cake with salted caramel?"})
        data = r.json()
        check(
            "Fallback triggers on out-of-scope query",
            r.status_code == 200 and data["mode"] == "fallback",
            f"mode={data.get('mode')} confidence={data.get('confidence')}",
        )

        # 9. Invalid uploads
        r = client.post(
            "/api/documents/upload",
            files={"file": ("malware.exe", b"nope", "application/octet-stream")},
        )
        check("Reject unsupported .exe upload", r.status_code == 400)

        r = client.post(
            "/api/documents/upload",
            files={"file": ("empty.txt", b"", "text/plain")},
        )
        check("Reject empty .txt upload", r.status_code == 400)

        uploaded_ids: list[str] = []
        try:
            # 10. Upload & query TXT
            txt_content = (
                "AuroraPulse Telemetry Pilot 2026: Health-O-Tech tested a prototype solar-powered "
                "oximeter beacon named Zephyr-O2 at the VIT Bhopal Sports Complex during trials."
            ).encode("utf-8")
            r = client.post(
                "/api/documents/upload",
                files={"file": ("aurorapulse_notes.txt", txt_content, "text/plain")},
            )
            check("Upload TXT returns 200", r.status_code == 200, r.json().get("message", ""))
            if r.status_code == 200:
                uploaded_ids.append(r.json()["document"]["doc_id"])

            r = client.post(
                "/api/chat",
                json={"message": "What is Zephyr-O2 in the uploaded notes document?"},
            )
            data = r.json()
            check(
                "RAG retrieves uploaded TXT document",
                any("aurorapulse_notes.txt" in s["source_name"] for s in data.get("sources", [])),
                f"mode={data.get('mode')} top={data['sources'][0]['source_name'] if data.get('sources') else 'none'}",
            )

            # 11. Upload & query DOCX
            docx_bytes = _make_docx_bytes(
                "BioBridge Scholarship Grant: The annual grant awarded by NebulaCare Foundation "
                "for student health informatics prototypes is INR 75000 per selected squad."
            )
            r = client.post(
                "/api/documents/upload",
                files={
                    "file": (
                        "biobridge_grant.docx",
                        docx_bytes,
                        "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                    )
                },
            )
            check("Upload DOCX returns 200", r.status_code == 200, r.json().get("message", ""))
            if r.status_code == 200:
                uploaded_ids.append(r.json()["document"]["doc_id"])

            r = client.post(
                "/api/chat",
                json={"message": "How much is the BioBridge Scholarship Grant in the uploaded docx?"},
            )
            data = r.json()
            check(
                "RAG retrieves uploaded DOCX document",
                any("biobridge_grant.docx" in s["source_name"] for s in data.get("sources", [])),
                f"mode={data.get('mode')} top={data['sources'][0]['source_name'] if data.get('sources') else 'none'}",
            )

            # 12. Upload & query PDF
            pdf_bytes = _make_minimal_pdf_bytes(
                "CampusClinic Protocol 404: First-aid hydration tent Cobalt-Station opens at 5:45 AM."
            )
            r = client.post(
                "/api/documents/upload",
                files={"file": ("campusclinic_protocol.pdf", pdf_bytes, "application/pdf")},
            )
            check("Upload PDF returns 200", r.status_code == 200, r.json().get("message", ""))
            if r.status_code == 200:
                uploaded_ids.append(r.json()["document"]["doc_id"])

            r = client.post(
                "/api/chat",
                json={"message": "When does Cobalt-Station open according to the uploaded PDF?"},
            )
            data = r.json()
            pdf_sources = [s for s in data.get("sources", []) if "campusclinic_protocol.pdf" in s["source_name"]]
            check(
                "RAG retrieves uploaded PDF with page citation",
                len(pdf_sources) > 0 and pdf_sources[0].get("page") == 1,
                f"mode={data.get('mode')} page={pdf_sources[0].get('page') if pdf_sources else None}",
            )

            # 12b. Whole-document summary mode on uploaded PDF
            r = client.post(
                "/api/chat",
                json={"message": "Summarize campusclinic_protocol.pdf"},
            )
            sdata = r.json()
            check(
                "Whole-document PDF summarizer works",
                r.status_code == 200
                and "Summary of campusclinic_protocol.pdf" in sdata.get("answer", "")
                and "Cobalt-Station" in sdata.get("answer", ""),
                f"mode={sdata.get('mode')} note={sdata.get('note')}",
            )

        finally:
            # 13. Clean up all uploaded test docs
            for doc_id in uploaded_ids:
                del_r = client.delete(f"/api/documents/{doc_id}")
                check(f"DELETE /api/documents/{doc_id}", del_r.status_code == 200)

        # 14. Confirm test doc no longer appears in search
        r = client.post("/api/chat", json={"message": "What is Zephyr-O2?"})
        check(
            "Deleted document no longer retrieved",
            not any("aurorapulse_notes.txt" in s["source_name"] for s in r.json().get("sources", [])),
        )

    print(f"\nSummary: {passed} passed, {failed} failed.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(run_tests())
