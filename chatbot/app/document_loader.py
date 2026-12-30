"""Document parsing (PDF, TXT, DOCX) and paragraph-aware overlapping chunking."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from docx import Document as DocxDocument
from pypdf import PdfReader

SUPPORTED_EXTENSIONS = {".pdf", ".txt", ".docx"}


class DocumentParseError(ValueError):
    """Raised when an uploaded document cannot be parsed or contains no extractable text."""


@dataclass
class RawChunk:
    text: str
    page: int | None = None


def normalize_whitespace(text: str) -> str:
    """Collapse noisy line breaks and spaces while keeping paragraph boundaries."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\x00", "")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    lines = [line.strip() for line in text.split("\n")]
    return "\n".join(lines).strip()


def split_text_into_chunks(
    text: str,
    chunk_size: int = 600,
    chunk_overlap: int = 120,
) -> list[str]:
    """Split text into overlapping chunks respecting paragraph and sentence boundaries."""
    cleaned = normalize_whitespace(text)
    if not cleaned:
        return []
    if len(cleaned) <= chunk_size:
        return [cleaned]

    if chunk_overlap >= chunk_size:
        chunk_overlap = max(0, chunk_size // 5)

    paragraphs = [p.strip() for p in cleaned.split("\n\n") if p.strip()]
    units: list[str] = []

    for para in paragraphs:
        if len(para) <= chunk_size:
            units.append(para)
        else:
            # Break long paragraph into sentences
            sentences = re.split(r"(?<=[.!?])\s+", para)
            for sentence in sentences:
                s = sentence.strip()
                if not s:
                    continue
                if len(s) <= chunk_size:
                    units.append(s)
                else:
                    # Hard-split very long unbroken string
                    step = max(1, chunk_size - chunk_overlap)
                    for start in range(0, len(s), step):
                        part = s[start : start + chunk_size].strip()
                        if part:
                            units.append(part)

    chunks: list[str] = []
    current = ""

    for unit in units:
        if not current:
            current = unit
            continue

        candidate = f"{current}\n\n{unit}"
        if len(candidate) <= chunk_size:
            current = candidate
        else:
            chunks.append(current)
            # Carry trailing overlap into the next chunk for continuity
            if chunk_overlap > 0 and len(current) > chunk_overlap:
                overlap_text = current[-chunk_overlap:]
                # Align overlap to a word boundary when possible
                space_idx = overlap_text.find(" ")
                if 0 < space_idx < len(overlap_text) - 20:
                    overlap_text = overlap_text[space_idx + 1 :]
                current = f"{overlap_text}\n\n{unit}"
                if len(current) > chunk_size + chunk_overlap:
                    current = unit
            else:
                current = unit

    if current.strip():
        chunks.append(current.strip())

    return chunks


def _try_ocr_pdf_page(file_path: Path, page_num: int) -> str:
    """Optional OCR fallback for scanned image-only PDF pages.

    Works automatically when `pytesseract`, `pdf2image`, and Tesseract-OCR are installed;
    otherwise returns an empty string so callers report a clear message.
    """
    try:
        import pytesseract  # type: ignore[import-not-found]
        from pdf2image import convert_from_path  # type: ignore[import-not-found]
    except ImportError:
        return ""

    try:
        images = convert_from_path(
            str(file_path),
            first_page=page_num,
            last_page=page_num,
            dpi=200,
        )
        if not images:
            return ""
        return normalize_whitespace(pytesseract.image_to_string(images[0]) or "")
    except Exception:
        return ""


def _extract_pdf_chunks(file_path: Path, chunk_size: int, chunk_overlap: int) -> list[RawChunk]:
    try:
        reader = PdfReader(str(file_path))
    except Exception as exc:
        raise DocumentParseError(f"Could not read PDF file: {exc}") from exc

    if not reader.pages:
        raise DocumentParseError("PDF contains no pages.")

    results: list[RawChunk] = []
    ocr_attempted = False
    for page_num, page in enumerate(reader.pages, start=1):
        try:
            page_text = page.extract_text() or ""
        except Exception:
            page_text = ""
        page_text = normalize_whitespace(page_text)
        if not page_text:
            ocr_attempted = True
            page_text = _try_ocr_pdf_page(file_path, page_num)
        if not page_text:
            continue
        for piece in split_text_into_chunks(page_text, chunk_size, chunk_overlap):
            results.append(RawChunk(text=piece, page=page_num))

    if not results:
        hint = (
            " Install Tesseract-OCR + `pip install pytesseract pdf2image` to enable automatic OCR."
            if ocr_attempted
            else ""
        )
        raise DocumentParseError(
            f"No extractable text found in PDF. Scanned image-only PDFs require OCR.{hint}"
        )
    return results


def _extract_txt_chunks(file_path: Path, chunk_size: int, chunk_overlap: int) -> list[RawChunk]:
    raw_bytes = file_path.read_bytes()
    if not raw_bytes:
        raise DocumentParseError("TXT file is empty.")

    text = None
    for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = raw_bytes.decode(encoding)
            break
        except UnicodeDecodeError:
            continue

    if text is None:
        raise DocumentParseError("Unable to decode text file encoding.")

    pieces = split_text_into_chunks(text, chunk_size, chunk_overlap)
    if not pieces:
        raise DocumentParseError("TXT file contains no readable text.")
    return [RawChunk(text=p, page=None) for p in pieces]


def _extract_docx_chunks(file_path: Path, chunk_size: int, chunk_overlap: int) -> list[RawChunk]:
    try:
        doc = DocxDocument(str(file_path))
    except Exception as exc:
        raise DocumentParseError(f"Could not read DOCX file: {exc}") from exc

    blocks: list[str] = []
    for para in doc.paragraphs:
        t = para.text.strip()
        if t:
            blocks.append(t)

    # Also extract table contents cleanly
    for table in doc.tables:
        for row in table.rows:
            cells = [cell.text.strip().replace("\n", " ") for cell in row.cells]
            cells = [c for c in cells if c]
            if cells:
                blocks.append(" | ".join(cells))

    full_text = "\n\n".join(blocks)
    pieces = split_text_into_chunks(full_text, chunk_size, chunk_overlap)
    if not pieces:
        raise DocumentParseError("DOCX file contains no readable text.")
    return [RawChunk(text=p, page=None) for p in pieces]


def load_and_chunk_document(
    file_path: Path,
    chunk_size: int = 600,
    chunk_overlap: int = 120,
) -> list[RawChunk]:
    """Dispatch extraction by file extension and return overlapping text chunks."""
    ext = file_path.suffix.lower()
    if ext not in SUPPORTED_EXTENSIONS:
        raise DocumentParseError(
            f"Unsupported file type '{ext}'. Allowed formats: PDF, TXT, DOCX."
        )
    if ext == ".pdf":
        return _extract_pdf_chunks(file_path, chunk_size, chunk_overlap)
    if ext == ".txt":
        return _extract_txt_chunks(file_path, chunk_size, chunk_overlap)
    return _extract_docx_chunks(file_path, chunk_size, chunk_overlap)


def sanitize_filename(filename: str) -> str:
    """Strip directory components and unsafe characters from uploaded filenames."""
    base = Path(filename).name
    stem = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(base).stem).strip("._-")
    ext = Path(base).suffix.lower()
    if not stem:
        stem = "document"
    return f"{stem[:80]}{ext}"
