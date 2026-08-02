"""Bounded document ingestion shared by API, CLI, and directory indexing."""

from dataclasses import dataclass
import hashlib
from pathlib import Path
from threading import Lock
import time
from typing import Any, Iterable, List, Optional
from uuid import NAMESPACE_URL, uuid4, uuid5

from src.document_processor import iter_file_chunks, validate_chunk_settings


@dataclass(frozen=True)
class IngestionResult:
    """Summary of one completed document ingestion."""

    document_id: str
    version_id: str
    content_sha256: str
    source_name: str
    chunks_indexed: int
    embedding_dimension: int
    unchanged: bool = False


def sha256_file(file_path: str) -> str:
    """Return a stable content identifier without loading the full file into memory."""
    digest = hashlib.sha256()
    with open(file_path, "rb") as file:
        for block in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def document_id_for_source(source_id: str) -> str:
    """Return a stable identifier for a source, independent of its contents."""
    if not source_id:
        raise ValueError("source_id must not be empty")
    return hashlib.sha256(source_id.encode("utf-8")).hexdigest()


def point_id_for_chunk(document_id: str, version_id: str, chunk_index: int) -> str:
    """Return a deterministic UUID for a chunk within one ingestion version."""
    return str(uuid5(NAMESPACE_URL, f"{document_id}:{version_id}:{chunk_index}"))


class IngestionService:
    """Embed and persist files in bounded batches using injected collaborators."""

    def __init__(
        self,
        embedding_service: Any,
        vector_store: Any,
        chunk_size: int,
        chunk_overlap: int,
        batch_size: int = 64,
    ) -> None:
        if batch_size <= 0:
            raise ValueError("batch_size must be greater than zero")
        validate_chunk_settings(chunk_size, chunk_overlap)
        self.embedding_service = embedding_service
        self.vector_store = vector_store
        self.chunk_size = chunk_size
        self.chunk_overlap = chunk_overlap
        self.batch_size = batch_size
        # Bound lock memory while preventing same-document version races inside
        # one API/CLI process. Different documents can still ingest in parallel.
        self._document_locks = tuple(Lock() for _ in range(64))

    def index_file(
        self,
        file_path: str,
        source_name: Optional[str] = None,
        source_id: Optional[str] = None,
    ) -> IngestionResult:
        """Stage a new document version and activate it only after all writes succeed."""
        source_name = source_name or Path(file_path).name
        source_id = source_id or str(Path(file_path).resolve())
        document_id = document_id_for_source(source_id)
        lock_index = int(document_id[:8], 16) % len(self._document_locks)
        with self._document_locks[lock_index]:
            return self._index_file_version(file_path, source_name, document_id)

    def _index_file_version(
        self,
        file_path: str,
        source_name: str,
        document_id: str,
    ) -> IngestionResult:
        """Build and atomically publish one version while its source lock is held."""
        content_sha256 = sha256_file(file_path)
        embedding_dimension = self.embedding_service.get_dimension()
        existing = self.vector_store.get_active_document(document_id)
        if existing and existing.get("content_sha256") == content_sha256:
            return IngestionResult(
                document_id=document_id,
                version_id=str(existing["document_version"]),
                content_sha256=content_sha256,
                source_name=source_name,
                chunks_indexed=int(existing.get("document_chunk_count") or 0),
                embedding_dimension=embedding_dimension,
                unchanged=True,
            )

        version_id = str(uuid4())
        indexed_at = time.time()
        version_order = time.time_ns()

        chunks = iter_file_chunks(
            file_path,
            self.chunk_size,
            self.chunk_overlap,
            source_name=source_name,
        )
        try:
            first_chunk = next(chunks)
        except StopIteration as error:
            raise ValueError("No content extracted from file") from error

        batch: List[dict[str, Any]] = [first_chunk]
        chunks_indexed = 0
        try:
            for chunk in chunks:
                batch.append(chunk)
                if len(batch) >= self.batch_size:
                    chunks_indexed += self._upsert_batch(
                        batch,
                        document_id,
                        version_id,
                        content_sha256,
                        source_name,
                        embedding_dimension,
                        indexed_at,
                        version_order,
                    )
                    batch.clear()

            if batch:
                chunks_indexed += self._upsert_batch(
                    batch,
                    document_id,
                    version_id,
                    content_sha256,
                    source_name,
                    embedding_dimension,
                    indexed_at,
                    version_order,
                )
        except Exception:
            try:
                self.vector_store.delete_document_version(document_id, version_id)
            except Exception:
                pass
            raise

        # Finalization is intentionally outside the staging cleanup block. If
        # its network response is ambiguous, retaining both versions is safer
        # than deleting the new version after the old one may already be gone.
        self.vector_store.finalize_document_version(
            document_id, version_id, chunks_indexed, version_order
        )

        return IngestionResult(
            document_id=document_id,
            version_id=version_id,
            content_sha256=content_sha256,
            source_name=source_name,
            chunks_indexed=chunks_indexed,
            embedding_dimension=embedding_dimension,
        )

    def _upsert_batch(
        self,
        chunks: Iterable[dict[str, Any]],
        document_id: str,
        version_id: str,
        content_sha256: str,
        source_name: str,
        embedding_dimension: int,
        indexed_at: float,
        version_order: int,
    ) -> int:
        """Embed and write one bounded batch, rejecting partial provider responses."""
        chunk_list = list(chunks)
        texts = [chunk["text"] for chunk in chunk_list]
        vectors = self.embedding_service.encode(texts)
        if len(vectors) != len(chunk_list):
            raise ValueError("embedding service returned a different number of vectors")
        if any(len(vector) != embedding_dimension for vector in vectors):
            raise ValueError("embedding vector dimension does not match the configured model")

        ids = [
            point_id_for_chunk(document_id, version_id, chunk["chunk_index"])
            for chunk in chunk_list
        ]
        payloads = []
        for chunk in chunk_list:
            metadata = {
                **chunk["metadata"],
                "document_id": document_id,
                "file_id": document_id,
                "file_name": source_name,
            }
            payloads.append(
                {
                    "text": chunk["text"],
                    "chunk_index": chunk["chunk_index"],
                    "document_id": document_id,
                    "document_version": version_id,
                    "content_sha256": content_sha256,
                    "active": False,
                    "is_document_head": chunk["chunk_index"] == 0,
                    "indexed_at": indexed_at,
                    "version_order": version_order,
                    "metadata": metadata,
                }
            )

        self.vector_store.add_points(ids, vectors, payloads)
        return len(chunk_list)
