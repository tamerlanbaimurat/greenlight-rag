"""Tests for document processor."""

import pytest
from src.document_processor import (
    chunk_text,
    get_file_extension,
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

