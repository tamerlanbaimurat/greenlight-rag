"""Document extraction and bounded, metadata-aware chunk generation."""

import os
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import docx
import pymupdf


def validate_chunk_settings(chunk_size: int, overlap: int) -> None:
    """Validate chunk settings before a loop can use them."""
    if chunk_size <= 0:
        raise ValueError("chunk_size must be greater than zero")
    if overlap < 0:
        raise ValueError("overlap must be greater than or equal to zero")
    if overlap >= chunk_size:
        raise ValueError("overlap must be smaller than chunk_size")


def read_text_file(file_path: str) -> str:
    """Read a UTF-8 text file, ignoring malformed characters."""
    with open(file_path, "r", encoding="utf-8", errors="ignore") as file:
        return file.read()


def iter_pdf_pages(file_path: str) -> Iterator[Tuple[int, str]]:
    """Yield PDF page text in order while keeping only one PDF open."""
    with pymupdf.open(file_path) as document:
        for page_number, page in enumerate(document, start=1):
            yield page_number, page.get_text()


def read_pdf_file(file_path: str) -> str:
    """Extract all PDF text while opening the document exactly once."""
    return "\n".join(text for _, text in iter_pdf_pages(file_path))


def read_docx_file(file_path: str) -> str:
    """Extract paragraphs from a Word document."""
    document = docx.Document(file_path)
    return "\n".join(paragraph.text for paragraph in document.paragraphs)


def get_file_extension(file_path: str) -> str:
    """Get the lowercase file extension without its leading dot."""
    return Path(file_path).suffix.lower().lstrip(".")


def extract_text_from_file(file_path: str) -> str:
    """Extract text from a supported file type."""
    extractors = {
        "txt": read_text_file,
        "md": read_text_file,
        "pdf": read_pdf_file,
        "docx": read_docx_file,
    }
    extension = get_file_extension(file_path)
    extractor = extractors.get(extension)
    if extractor is None:
        raise ValueError(f"Unsupported file type: {extension}")
    return extractor(file_path)


def _find_chunk_end(text: str, start: int, chunk_size: int) -> int:
    """Choose a paragraph or whitespace boundary without exceeding the limit."""
    limit = min(start + chunk_size, len(text))
    if limit == len(text):
        return limit

    candidates = (
        text.rfind("\n\n", start + 1, limit + 1),
        text.rfind("\n", start + 1, limit + 1),
        text.rfind(" ", start + 1, limit + 1),
        text.rfind("\t", start + 1, limit + 1),
    )
    boundary = max(candidates)
    return boundary if boundary > start else limit


def iter_text_chunks(text: str, chunk_size: int, overlap: int) -> Iterator[str]:
    """Yield whitespace-aware overlapping chunks without creating a chunk list."""
    validate_chunk_settings(chunk_size, overlap)
    text = text.strip()
    start = 0

    while start < len(text):
        end = _find_chunk_end(text, start, chunk_size)
        chunk = text[start:end].strip()
        if chunk:
            yield chunk

        if end >= len(text):
            break

        next_start = max(start + 1, end - overlap)
        while next_start < len(text) and text[next_start].isspace():
            next_start += 1
        start = next_start


def chunk_text(text: str, chunk_size: int, overlap: int) -> List[str]:
    """Compatibility wrapper that returns all generated chunks as a list."""
    return list(iter_text_chunks(text, chunk_size, overlap))


def get_file_metadata(file_path: str, source_name: Optional[str] = None) -> Dict[str, Any]:
    """Return stable source metadata without exposing a temporary upload path."""
    path = Path(file_path)
    stat = path.stat()
    name = source_name or path.name
    return {
        "filename": name,
        "source_name": name,
        "extension": get_file_extension(name),
        "size_bytes": stat.st_size,
        "modified_time": stat.st_mtime,
    }


def iter_file_chunks(
    file_path: str,
    chunk_size: int,
    overlap: int,
    source_name: Optional[str] = None,
) -> Iterator[Dict[str, Any]]:
    """Yield chunk records one at a time, retaining page metadata for PDFs."""
    validate_chunk_settings(chunk_size, overlap)
    metadata = get_file_metadata(file_path, source_name)
    extension = get_file_extension(file_path)
    chunk_index = 0

    if extension == "pdf":
        sections: Iterator[Tuple[Optional[int], str]] = iter_pdf_pages(file_path)
    else:
        sections = iter(((None, extract_text_from_file(file_path)),))

    for page_number, text in sections:
        for text_chunk in iter_text_chunks(text, chunk_size, overlap):
            chunk_metadata = dict(metadata)
            if page_number is not None:
                chunk_metadata["page_number"] = page_number
            yield {
                "text": text_chunk,
                "chunk_index": chunk_index,
                "metadata": chunk_metadata,
            }
            chunk_index += 1


def process_file(
    file_path: str,
    chunk_size: int,
    overlap: int,
    source_name: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Process a file into chunks; retained for the existing API and CLI."""
    return list(iter_file_chunks(file_path, chunk_size, overlap, source_name))


def validate_file_size(file_path: str, max_size_mb: int) -> bool:
    """Check whether a file size is within the allowed limit."""
    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
    return file_size_mb <= max_size_mb
