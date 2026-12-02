"""PDF and text document ingestion with page and character-offset provenance."""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class DocumentChunk:
    """A single traceable chunk extracted from a source document."""

    chunk_id: str
    doc_id: str
    page: int
    char_start: int
    char_end: int
    text: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "chunk_id": self.chunk_id,
            "doc_id": self.doc_id,
            "page": self.page,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "text": self.text,
        }


def _sanitize_doc_id(name: str) -> str:
    stem = Path(name).stem or "document"
    return re.sub(r"[^a-zA-Z0-9_-]+", "_", stem).strip("_").lower() or "document"


def chunk_text(
    text: str,
    doc_id: str,
    page: int = 1,
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> list[DocumentChunk]:
    """Split text into overlapping chunks while preserving character offsets."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be positive.")
    if chunk_overlap < 0 or chunk_overlap >= chunk_size:
        raise ValueError("chunk_overlap must be >= 0 and < chunk_size.")

    cleaned = text.strip()
    if not cleaned:
        return []

    chunks: list[DocumentChunk] = []
    start = 0
    idx = 0
    step = chunk_size - chunk_overlap

    while start < len(cleaned):
        end = min(start + chunk_size, len(cleaned))
        slice_text = cleaned[start:end].strip()
        if slice_text:
            idx += 1
            chunk_id = f"{doc_id}::p{page}::c{idx}"
            chunks.append(
                DocumentChunk(
                    chunk_id=chunk_id,
                    doc_id=doc_id,
                    page=page,
                    char_start=start,
                    char_end=end,
                    text=slice_text,
                )
            )
        if end >= len(cleaned):
            break
        start += step

    return chunks


def ingest_pdf_bytes(
    data: bytes,
    filename: str = "uploaded.pdf",
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> list[DocumentChunk]:
    """Extract text per page from PDF bytes using PyMuPDF and chunk with provenance."""
    try:
        import fitz  # PyMuPDF
    except ImportError as exc:
        raise RuntimeError(
            "PyMuPDF (pymupdf) is required for PDF ingestion. Install with: pip install pymupdf"
        ) from exc

    doc_id = _sanitize_doc_id(filename)
    all_chunks: list[DocumentChunk] = []

    with fitz.open(stream=data, filetype="pdf") as doc:
        for page_index, page in enumerate(doc, start=1):
            page_text = page.get_text("text") or ""
            page_chunks = chunk_text(
                page_text,
                doc_id=doc_id,
                page=page_index,
                chunk_size=chunk_size,
                chunk_overlap=chunk_overlap,
            )
            all_chunks.extend(page_chunks)

    return all_chunks


def ingest_pdf_file(
    path: str | Path,
    chunk_size: int = 800,
    chunk_overlap: int = 150,
) -> list[DocumentChunk]:
    """Read a PDF file from disk and return traceable DocumentChunks."""
    pdf_path = Path(path)
    if not pdf_path.exists():
        raise FileNotFoundError(f"PDF file not found: {pdf_path}")
    return ingest_pdf_bytes(
        pdf_path.read_bytes(),
        filename=pdf_path.name,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
