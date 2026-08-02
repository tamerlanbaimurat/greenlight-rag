"""Tests for bounded ingestion with mocked provider and vector store."""

from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Lock
import time

import pytest

from src.ingestion_service import (
    IngestionService,
    document_id_for_source,
    point_id_for_chunk,
    sha256_file,
)


class FakeEmbeddingService:
    def __init__(self, dimension=3):
        self.dimension = dimension
        self.calls = []

    def get_dimension(self):
        return self.dimension

    def encode(self, texts):
        self.calls.append(list(texts))
        return [[float(index)] * self.dimension for index, _ in enumerate(texts)]


class FakeVectorStore:
    def __init__(self):
        self.deleted_document_ids = []
        self.deleted_versions = []
        self.finalized_versions = []
        self.active_versions = {}
        self.upserts = []
        self.active_documents = {}

    def get_active_document(self, document_id):
        return self.active_documents.get(document_id)

    def delete_document(self, document_id):
        self.deleted_document_ids.append(document_id)

    def add_points(self, ids, vectors, payloads):
        self.upserts.append((ids, vectors, payloads))

    def delete_document_version(self, document_id, version_id):
        self.deleted_versions.append((document_id, version_id))

    def finalize_document_version(
        self, document_id, version_id, document_chunk_count, version_order
    ):
        self.finalized_versions.append(
            (document_id, version_id, document_chunk_count, version_order)
        )
        self.active_versions[document_id] = version_id
        self.active_documents[document_id] = {
            "document_version": version_id,
            "document_chunk_count": document_chunk_count,
            "content_sha256": self.upserts[-1][2][0]["content_sha256"],
        }


def test_ingestion_uses_bounded_batches_and_stable_ids(tmp_path):
    source = tmp_path / "temporary-upload.txt"
    source.write_text("one two three four five six seven eight nine ten")
    embeddings = FakeEmbeddingService()
    vector_store = FakeVectorStore()
    service = IngestionService(embeddings, vector_store, chunk_size=12, chunk_overlap=3, batch_size=2)

    result = service.index_file(str(source), source_name="original.txt")

    assert result.document_id == document_id_for_source(str(source.resolve()))
    assert result.content_sha256 == sha256_file(str(source))
    assert result.chunks_indexed > 2
    assert vector_store.deleted_document_ids == []
    assert len(vector_store.finalized_versions) == 1
    finalized = vector_store.finalized_versions[0]
    assert finalized[:3] == (result.document_id, result.version_id, result.chunks_indexed)
    assert finalized[3] > 0
    assert all(len(call) <= 2 for call in embeddings.calls)
    stored_ids = [point_id for ids, _, _ in vector_store.upserts for point_id in ids]
    assert stored_ids == [
        point_id_for_chunk(result.document_id, result.version_id, index)
        for index in range(result.chunks_indexed)
    ]
    metadata = vector_store.upserts[0][2][0]["metadata"]
    payload = vector_store.upserts[0][2][0]
    assert metadata["source_name"] == "original.txt"
    assert metadata["filename"] == "original.txt"
    assert metadata["document_id"] == result.document_id
    assert "filepath" not in metadata
    assert payload["document_id"] == result.document_id
    assert payload["document_version"] == result.version_id
    assert payload["content_sha256"] == result.content_sha256
    assert payload["active"] is False
    assert payload["is_document_head"] is True
    assert payload["version_order"] == finalized[3]
    assert all(
        payload["indexed_at"] == vector_store.upserts[0][2][0]["indexed_at"]
        for _, _, payloads in vector_store.upserts
        for payload in payloads
    )


def test_ingestion_rejects_partial_embedding_response(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("content")
    vector_store = FakeVectorStore()

    class PartialEmbeddingService(FakeEmbeddingService):
        def encode(self, texts):
            return []

    service = IngestionService(PartialEmbeddingService(), vector_store, 100, 0)

    with pytest.raises(ValueError, match="different number"):
        service.index_file(str(source))


def test_point_ids_are_deterministic():
    assert point_id_for_chunk("document", "version", 1) == point_id_for_chunk("document", "version", 1)
    assert point_id_for_chunk("document", "version", 1) != point_id_for_chunk("document", "version", 2)


def test_ingestion_rejects_invalid_chunk_settings_before_writing():
    with pytest.raises(ValueError, match="overlap"):
        IngestionService(FakeEmbeddingService(), FakeVectorStore(), 10, 10)


def test_ingestion_rejects_empty_documents_before_deleting(tmp_path):
    source = tmp_path / "empty.txt"
    source.write_text("\n\n")
    vector_store = FakeVectorStore()
    service = IngestionService(FakeEmbeddingService(), vector_store, 100, 0)

    with pytest.raises(ValueError, match="No content"):
        service.index_file(str(source))

    assert vector_store.deleted_document_ids == []


def test_same_content_with_different_sources_has_distinct_document_ids(tmp_path):
    source = tmp_path / "shared.txt"
    source.write_text("identical content")
    service = IngestionService(FakeEmbeddingService(), FakeVectorStore(), 100, 0)

    first = service.index_file(str(source), source_name="first.txt", source_id="drive://first")
    second = service.index_file(str(source), source_name="second.txt", source_id="drive://second")

    assert first.content_sha256 == second.content_sha256
    assert first.document_id != second.document_id


def test_failed_batch_keeps_old_active_version(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("one two three four five six seven eight nine")
    vector_store = FakeVectorStore()
    document_id = document_id_for_source(str(source.resolve()))
    vector_store.active_versions[document_id] = "old-version"

    class FailingEmbeddingService(FakeEmbeddingService):
        def encode(self, texts):
            if self.calls:
                raise RuntimeError("provider failure")
            return super().encode(texts)

    service = IngestionService(
        FailingEmbeddingService(), vector_store, chunk_size=12, chunk_overlap=3, batch_size=2
    )

    with pytest.raises(RuntimeError, match="provider failure"):
        service.index_file(str(source))

    assert vector_store.active_versions[document_id] == "old-version"
    assert vector_store.finalized_versions == []
    assert len(vector_store.deleted_versions) == 1


def test_same_document_ingestions_are_serialized(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("content to embed")

    class TrackingEmbeddingService(FakeEmbeddingService):
        def __init__(self):
            super().__init__()
            self._lock = Lock()
            self.active_calls = 0
            self.max_active_calls = 0

        def encode(self, texts):
            with self._lock:
                self.active_calls += 1
                self.max_active_calls = max(self.max_active_calls, self.active_calls)
            time.sleep(0.02)
            try:
                return super().encode(texts)
            finally:
                with self._lock:
                    self.active_calls -= 1

    embeddings = TrackingEmbeddingService()
    service = IngestionService(embeddings, FakeVectorStore(), 100, 0)

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [executor.submit(service.index_file, str(source)) for _ in range(2)]
        [future.result() for future in futures]

    assert embeddings.max_active_calls == 1


def test_unchanged_document_skips_embedding_and_writes(tmp_path):
    source = tmp_path / "source.txt"
    source.write_text("unchanged content")
    embeddings = FakeEmbeddingService()
    vector_store = FakeVectorStore()
    service = IngestionService(embeddings, vector_store, 100, 0)

    first = service.index_file(str(source))
    calls_after_first = len(embeddings.calls)
    upserts_after_first = len(vector_store.upserts)
    second = service.index_file(str(source))

    assert first.unchanged is False
    assert second.unchanged is True
    assert second.version_id == first.version_id
    assert len(embeddings.calls) == calls_after_first
    assert len(vector_store.upserts) == upserts_after_first
