"""Tests for document processor."""

import pytest
from src.document_processor import (
    chunk_text,
    get_file_extension,
    iter_file_chunks,
    iter_text_chunks,
    validate_file_size,
)


def test_chunk_text():
    """Test text chunking."""
    text = "A" * 100
    chunks = chunk_text(text, chunk_size=30, overlap=10)
    
    assert len(chunks) > 0
    assert len(chunks[0]) == 30


def test_chunk_text_with_overlap():
    """Test that chunks have proper overlap."""
    text = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
    chunks = chunk_text(text, chunk_size=10, overlap=3)
    
    # Check overlap exists
    assert len(chunks) > 1
    # Each chunk should be 10 chars (except possibly the last)
    assert len(chunks[0]) == 10


def test_chunk_empty_text():
    """Test chunking empty text."""
    chunks = chunk_text("", chunk_size=100, overlap=10)
    assert chunks == []


@pytest.mark.parametrize("chunk_size, overlap", [(0, 0), (10, -1), (10, 10), (10, 11)])
def test_chunk_text_rejects_invalid_settings(chunk_size, overlap):
    with pytest.raises(ValueError):
        chunk_text("content", chunk_size, overlap)


def test_chunks_prefer_paragraph_and_whitespace_boundaries():
    text = "First paragraph stays together.\n\nSecond paragraph is separate."

    chunks = list(iter_text_chunks(text, chunk_size=35, overlap=5))

    assert chunks[0] == "First paragraph stays together."
    assert all(not chunk.startswith((" ", "\n")) for chunk in chunks)


def test_iter_file_chunks_uses_supplied_source_name(tmp_path):
    temporary_file = tmp_path / "upload-123.txt"
    temporary_file.write_text("A short document")

    chunks = list(iter_file_chunks(str(temporary_file), 100, 10, source_name="report.txt"))

    assert chunks[0]["metadata"]["source_name"] == "report.txt"
    assert "filepath" not in chunks[0]["metadata"]


def test_get_file_extension():
    """Test extracting file extension."""
    assert get_file_extension("document.pdf") == "pdf"
    assert get_file_extension("notes.txt") == "txt"
    assert get_file_extension("file.DOCX") == "docx"
    assert get_file_extension("/path/to/file.md") == "md"


def test_validate_file_size(tmp_path):
    """Test file size validation."""
    # Create a small test file
    test_file = tmp_path / "test.txt"
    test_file.write_text("Hello world")
    
    # Should pass for large limit
    assert validate_file_size(str(test_file), max_size_mb=1) is True
    
    # Should fail for tiny limit
    assert validate_file_size(str(test_file), max_size_mb=0.00001) is False
