"""Document processing utilities for extracting text from various file types."""

import os
from pathlib import Path
from typing import List, Dict, Any
from concurrent.futures import ThreadPoolExecutor
import pymupdf
import docx


def read_text_file(file_path: str) -> str:
    """Read content from a plain text file.
    
    Args:
        file_path: Path to the text file
        
    Returns:
        File content as string
    """
    with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
        return f.read()


def read_pdf_file(file_path: str) -> str:
    """Extract text from PDF with parallel page processing."""
    def extract_page_text(page_num, doc_path):
        doc = pymupdf.open(doc_path)
        return doc[page_num].get_text()
    
    with pymupdf.open(file_path) as doc:
        page_count = len(doc)
    
    # Process pages in parallel
    with ThreadPoolExecutor(max_workers=8) as executor:
        texts = list(executor.map(
            lambda i: extract_page_text(i, file_path),
            range(page_count)
        ))
    
    return "\n".join(texts)


def read_docx_file(file_path: str) -> str:
    """Extract text from a Word document.
    
    Args:
        file_path: Path to the DOCX file
        
    Returns:
        Extracted text content
    """
    doc = docx.Document(file_path)
    return "\n".join([paragraph.text for paragraph in doc.paragraphs])


def get_file_extension(file_path: str) -> str:
    """Get the file extension in lowercase.
    
    Args:
        file_path: Path to the file
        
    Returns:
        File extension without the dot
    """
    return Path(file_path).suffix.lower().lstrip(".")


def extract_text_from_file(file_path: str) -> str:
    """Extract text from a file based on its extension.
    
    Args:
        file_path: Path to the file
        
    Returns:
        Extracted text content
        
    Raises:
        ValueError: If file type is not supported
    """
    extension = get_file_extension(file_path)
    
    extractors = {
        "txt": read_text_file,
        "md": read_text_file,
        "pdf": read_pdf_file,
        "docx": read_docx_file,
    }
    
    extractor = extractors.get(extension)
    if extractor is None:
        raise ValueError(f"Unsupported file type: {extension}")
    
    return extractor(file_path)


def chunk_text(text: str, chunk_size: int, overlap: int) -> List[str]:
    """Split text into overlapping chunks.
    
    Args:
        text: Text to split
        chunk_size: Size of each chunk in characters
        overlap: Number of overlapping characters between chunks
        
    Returns:
        List of text chunks
    """
    if not text:
        return []
    
    chunks = []
    start = 0
    text_length = len(text)
    
    while start < text_length:
        end = start + chunk_size
        chunk = text[start:end]
        chunks.append(chunk)
        start += chunk_size - overlap
    
    return chunks


def get_file_metadata(file_path: str) -> Dict[str, Any]:
    """Extract metadata from a file.
    
    Args:
        file_path: Path to the file
        
    Returns:
        Dictionary containing file metadata
    """
    path = Path(file_path)
    stat = path.stat()
    
    return {
        "filename": path.name,
        "filepath": str(path.absolute()),
        "extension": get_file_extension(file_path),
        "size_bytes": stat.st_size,
        "modified_time": stat.st_mtime,
    }


def process_file(
    file_path: str,
    chunk_size: int,
    overlap: int,
) -> List[Dict[str, Any]]:
    """Process a file into chunks with metadata.
    
    Args:
        file_path: Path to the file to process
        chunk_size: Size of each chunk
        overlap: Overlap between chunks
        
    Returns:
        List of dictionaries containing chunks and metadata
    """
    text = extract_text_from_file(file_path)
    chunks = chunk_text(text, chunk_size, overlap)
    metadata = get_file_metadata(file_path)
    
    return [
        {
            "text": chunk,
            "chunk_index": idx,
            "metadata": metadata,
        }
        for idx, chunk in enumerate(chunks)
    ]


def validate_file_size(file_path: str, max_size_mb: int) -> bool:
    """Check if file size is within the allowed limit.
    
    Args:
        file_path: Path to the file
        max_size_mb: Maximum allowed size in megabytes
        
    Returns:
        True if file size is acceptable, False otherwise
    """
    file_size_mb = os.path.getsize(file_path) / (1024 * 1024)
    return file_size_mb <= max_size_mb

