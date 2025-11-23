"""Tests for embedding service."""

import pytest
from src.embedding_service import EmbeddingService, create_embedding_service


def test_create_embedding_service():
    """Test creating an embedding service."""
    service = create_embedding_service("sentence-transformers/all-MiniLM-L6-v2")
    assert isinstance(service, EmbeddingService)


def test_encode_single():
    """Test encoding a single text."""
    service = create_embedding_service("sentence-transformers/all-MiniLM-L6-v2")
    embedding = service.encode_single("Hello world")
    
    assert isinstance(embedding, list)
    assert len(embedding) > 0
    assert all(isinstance(x, float) for x in embedding)


def test_encode_multiple():
    """Test encoding multiple texts."""
    service = create_embedding_service("sentence-transformers/all-MiniLM-L6-v2")
    texts = ["Hello world", "Machine learning", "Python programming"]
    embeddings = service.encode(texts)
    
    assert len(embeddings) == len(texts)
    assert all(isinstance(emb, list) for emb in embeddings)


def test_get_dimension():
    """Test getting embedding dimension."""
    service = create_embedding_service("sentence-transformers/all-MiniLM-L6-v2")
    dimension = service.get_dimension()
    
    assert isinstance(dimension, int)
    assert dimension > 0

