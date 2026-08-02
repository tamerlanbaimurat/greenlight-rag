"""Qdrant-backed vector storage."""

from __future__ import annotations

from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    Direction,
    FieldCondition,
    Filter,
    MatchValue,
    OrderBy,
    PayloadSchemaType,
    PointStruct,
    Range,
    VectorParams,
)


class CollectionSchemaMismatchError(RuntimeError):
    """Raised when a collection was created for a different embedding schema."""


class VectorStore:
    """Small, synchronous Qdrant adapter used from bounded worker threads."""

    def __init__(
        self,
        host: str,
        port: int,
        collection_name: str,
        vectors_on_disk: bool = True,
    ):
        self.collection_name = collection_name
        self.vectors_on_disk = vectors_on_disk
        self._client = QdrantClient(host=host, port=port)

    def close(self) -> None:
        """Release the underlying HTTP connection pool."""
        self._client.close()

    def collection_exists(self) -> bool:
        return self._client.collection_exists(self.collection_name)

    def create_collection(
        self,
        dimension: int,
        *,
        schema_metadata: dict[str, Any] | None = None,
        recreate: bool = False,
    ) -> None:
        """Create the collection and its indexes.

        Existing collections are preserved unless ``recreate`` is explicit.
        """
        if dimension <= 0:
            raise ValueError("Embedding dimension must be greater than zero")

        if self.collection_exists():
            if not recreate:
                self.validate_schema(dimension, schema_metadata)
                self._ensure_payload_indexes()
                return
            self._client.delete_collection(self.collection_name)

        try:
            self._client.create_collection(
                collection_name=self.collection_name,
                vectors_config=VectorParams(
                    size=dimension,
                    distance=Distance.COSINE,
                    on_disk=self.vectors_on_disk,
                ),
                on_disk_payload=True,
                metadata=schema_metadata,
            )
        except Exception:
            # Another process may have created the collection after our
            # existence check. Accept only a collection with the same schema.
            if not self.collection_exists():
                raise
            self.validate_schema(dimension, schema_metadata)
            self._ensure_payload_indexes()
            return
        self._ensure_payload_indexes()

    def _ensure_payload_indexes(self) -> None:
        """Create the filter indexes idempotently on every startup."""
        self._client.create_payload_index(
            collection_name=self.collection_name,
            field_name="document_id",
            field_schema=PayloadSchemaType.KEYWORD,
            wait=True,
        )
        self._client.create_payload_index(
            collection_name=self.collection_name,
            field_name="document_version",
            field_schema=PayloadSchemaType.KEYWORD,
            wait=True,
        )
        self._client.create_payload_index(
            collection_name=self.collection_name,
            field_name="version_order",
            field_schema=PayloadSchemaType.INTEGER,
            wait=True,
        )
        self._client.create_payload_index(
            collection_name=self.collection_name,
            field_name="active",
            field_schema=PayloadSchemaType.BOOL,
            wait=True,
        )
        self._client.create_payload_index(
            collection_name=self.collection_name,
            field_name="is_document_head",
            field_schema=PayloadSchemaType.BOOL,
            wait=True,
        )
        self._client.create_payload_index(
            collection_name=self.collection_name,
            field_name="indexed_at",
            field_schema=PayloadSchemaType.FLOAT,
            wait=True,
        )

    def ensure_collection(
        self,
        dimension: int,
        schema_metadata: dict[str, Any] | None = None,
    ) -> None:
        """Create a missing collection or validate an existing one."""
        self.create_collection(dimension, schema_metadata=schema_metadata)

    def validate_schema(
        self,
        dimension: int,
        schema_metadata: dict[str, Any] | None = None,
    ) -> None:
        """Refuse to mix vectors produced by incompatible configurations."""
        info = self._client.get_collection(self.collection_name)
        vectors = info.config.params.vectors
        actual_dimension = getattr(vectors, "size", None)
        if actual_dimension != dimension:
            raise CollectionSchemaMismatchError(
                f"Collection '{self.collection_name}' has dimension "
                f"{actual_dimension}, expected {dimension}. Recreate the collection."
            )

        expected_metadata = schema_metadata or {}
        actual_metadata = info.config.metadata or {}
        mismatches = {
            key: (actual_metadata.get(key), value)
            for key, value in expected_metadata.items()
            if actual_metadata.get(key) != value
        }
        if mismatches:
            details = ", ".join(
                f"{key}={actual!r} (expected {expected!r})"
                for key, (actual, expected) in mismatches.items()
            )
            raise CollectionSchemaMismatchError(
                f"Collection '{self.collection_name}' uses a different schema: "
                f"{details}. Recreate the collection."
            )

    def add_points(
        self,
        ids: list[str | int],
        vectors: list[list[float]],
        payloads: list[dict[str, Any]],
    ) -> None:
        """Upsert one bounded batch after validating aligned inputs."""
        lengths = {len(ids), len(vectors), len(payloads)}
        if len(lengths) != 1:
            raise ValueError("ids, vectors, and payloads must have equal lengths")
        if not ids:
            return

        points = [
            PointStruct(id=point_id, vector=vector, payload=payload)
            for point_id, vector, payload in zip(ids, vectors, payloads, strict=True)
        ]
        self._client.upsert(
            collection_name=self.collection_name,
            points=points,
            wait=True,
        )

    def delete_document(self, document_id: str) -> None:
        """Delete every chunk belonging to a document."""
        self._client.delete(
            collection_name=self.collection_name,
            points_selector=Filter(
                must=[
                    FieldCondition(
                        key="document_id",
                        match=MatchValue(value=document_id),
                    )
                ]
            ),
            wait=True,
        )

    def delete_document_version(self, document_id: str, version_id: str) -> None:
        """Delete an inactive staged version after an ingestion failure."""
        self._client.delete(
            collection_name=self.collection_name,
            points_selector=self._document_version_filter(document_id, version_id),
            wait=True,
        )

    def finalize_document_version(
        self,
        document_id: str,
        version_id: str,
        document_chunk_count: int,
        version_order: int,
    ) -> None:
        """Activate a staged version, then remove only strictly older versions.

        The ordered deletion is safe when another process publishes the same
        document concurrently: an older finalizer can never delete a newer
        staged or active version.
        """
        if document_chunk_count <= 0:
            raise ValueError("document_chunk_count must be greater than zero")
        if version_order <= 0:
            raise ValueError("version_order must be greater than zero")

        version_filter = self._document_version_filter(document_id, version_id)
        self._client.set_payload(
            collection_name=self.collection_name,
            payload={"active": True},
            points=version_filter,
            wait=True,
        )
        self._client.set_payload(
            collection_name=self.collection_name,
            payload={"document_chunk_count": document_chunk_count},
            points=Filter(
                must=[
                    *version_filter.must,
                    FieldCondition(
                        key="is_document_head", match=MatchValue(value=True)
                    ),
                ]
            ),
            wait=True,
        )
        self._client.delete(
            collection_name=self.collection_name,
            points_selector=Filter(
                must=[
                    FieldCondition(
                        key="document_id", match=MatchValue(value=document_id)
                    ),
                    FieldCondition(
                        key="version_order", range=Range(lt=version_order)
                    ),
                ],
                # qdrant-client models numeric range bounds as floats. A
                # nanosecond timestamp can therefore round upward and match
                # itself. Always exclude the version we just activated.
                must_not=[
                    FieldCondition(
                        key="document_version",
                        match=MatchValue(value=version_id),
                    )
                ],
            ),
            wait=True,
        )

    @staticmethod
    def _document_version_filter(document_id: str, version_id: str) -> Filter:
        return Filter(
            must=[
                FieldCondition(key="document_id", match=MatchValue(value=document_id)),
                FieldCondition(
                    key="document_version", match=MatchValue(value=version_id)
                ),
            ]
        )

    def search(
        self,
        query_vector: list[float],
        limit: int = 10,
        score_threshold: float | None = None,
    ) -> list[dict[str, Any]]:
        results = self._client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            limit=limit,
            score_threshold=score_threshold,
            query_filter=Filter(
                must=[FieldCondition(key="active", match=MatchValue(value=True))]
            ),
            with_payload=True,
        ).points
        return [
            {"id": result.id, "score": result.score, "payload": result.payload or {}}
            for result in results
        ]

    def search_with_filter(
        self,
        query_vector: list[float],
        filter_field: str,
        filter_value: str,
        limit: int = 10,
    ) -> list[dict[str, Any]]:
        results = self._client.query_points(
            collection_name=self.collection_name,
            query=query_vector,
            query_filter=Filter(
                must=[
                    FieldCondition(key="active", match=MatchValue(value=True)),
                    FieldCondition(
                        key=filter_field,
                        match=MatchValue(value=filter_value),
                    )
                ]
            ),
            limit=limit,
            with_payload=True,
        ).points
        return [
            {"id": result.id, "score": result.score, "payload": result.payload or {}}
            for result in results
        ]

    def get_collection_info(self) -> dict[str, Any]:
        info = self._client.get_collection(self.collection_name)
        status = getattr(info.status, "value", info.status)
        return {
            "points_count": info.points_count or 0,
            "indexed_vectors_count": info.indexed_vectors_count or 0,
            "segments_count": info.segments_count,
            "status": str(status),
            "collection_name": self.collection_name,
        }

    def get_documents(self, limit: int = 100) -> list[dict[str, Any]]:
        """List document-head payloads without loading every chunk."""
        points, _ = self._client.scroll(
            collection_name=self.collection_name,
            scroll_filter=Filter(
                must=[
                    FieldCondition(key="active", match=MatchValue(value=True)),
                    FieldCondition(
                        key="is_document_head",
                        match=MatchValue(value=True),
                    )
                ]
            ),
            limit=limit,
            with_payload=True,
            with_vectors=False,
            order_by=OrderBy(key="indexed_at", direction=Direction.DESC),
        )

        documents = []
        for point in points:
            payload = point.payload or {}
            metadata = payload.get("metadata") or {}
            documents.append(
                {
                    "id": payload.get("document_id", str(point.id)),
                    "name": metadata.get("filename", "Unknown"),
                    "chunks": payload.get("document_chunk_count"),
                    "indexed_at": payload.get("indexed_at"),
                    "size_bytes": metadata.get("size_bytes"),
                }
            )

        return documents

    def get_active_document(self, document_id: str) -> dict[str, Any] | None:
        """Return the active document-head payload for unchanged-file checks."""
        points, _ = self._client.scroll(
            collection_name=self.collection_name,
            scroll_filter=Filter(
                must=[
                    FieldCondition(
                        key="document_id", match=MatchValue(value=document_id)
                    ),
                    FieldCondition(key="active", match=MatchValue(value=True)),
                    FieldCondition(
                        key="is_document_head", match=MatchValue(value=True)
                    ),
                ]
            ),
            limit=1,
            with_payload=True,
            with_vectors=False,
        )
        if not points:
            return None
        return points[0].payload or None

    # Backward-compatible name used by earlier callers.
    def get_all_documents(self) -> list[dict[str, Any]]:
        return self.get_documents()


def create_vector_store(
    host: str,
    port: int,
    collection_name: str,
    vectors_on_disk: bool = True,
) -> VectorStore:
    return VectorStore(host, port, collection_name, vectors_on_disk)
