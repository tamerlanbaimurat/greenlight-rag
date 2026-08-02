"""Small in-memory Qdrant contract test with no external server."""

from qdrant_client import QdrantClient

from src.vector_store import VectorStore


def test_versioned_ingestion_and_search_against_qdrant_client():
    store = VectorStore.__new__(VectorStore)
    store.collection_name = "integration"
    store.vectors_on_disk = False
    store._client = QdrantClient(":memory:")

    try:
        schema = {"schema_version": 2, "embedding_model": "test-model"}
        store.create_collection(2, schema_metadata=schema)
        store.add_points(
            [1],
            [[1.0, 0.0]],
            [
                {
                    "text": "old",
                    "document_id": "document",
                    "document_version": "old-version",
                    "version_order": 1,
                    "active": False,
                    "is_document_head": True,
                    "indexed_at": 1.0,
                    "metadata": {"filename": "document.txt"},
                }
            ],
        )
        store.finalize_document_version("document", "old-version", 1, 1)

        store.add_points(
            [2],
            [[1.0, 0.0]],
            [
                {
                    "text": "new",
                    "document_id": "document",
                    "document_version": "new-version",
                    "version_order": 2,
                    "active": False,
                    "is_document_head": True,
                    "indexed_at": 2.0,
                    "metadata": {"filename": "document.txt"},
                }
            ],
        )
        store.finalize_document_version("document", "new-version", 1, 2)

        results = store.search([1.0, 0.0])
        assert [result["payload"]["text"] for result in results] == ["new"]
        assert store.get_documents() == [
            {
                "id": "document",
                "name": "document.txt",
                "chunks": 1,
                "indexed_at": 2.0,
                "size_bytes": None,
            }
        ]
        store.ensure_collection(2, schema)
    finally:
        store.close()


def test_finalize_never_deletes_current_version_when_range_bound_loses_precision():
    store = VectorStore.__new__(VectorStore)
    store.collection_name = "precision_regression"
    store.vectors_on_disk = False
    store._client = QdrantClient(":memory:")

    try:
        store.create_collection(2)
        # qdrant-client coerces Range bounds to float. This particular integer
        # rounds upward, so an unguarded `version_order < bound` filter matches
        # the same integer stored in the payload.
        version_order = 2**60 + 200
        store.add_points(
            [1],
            [[1.0, 0.0]],
            [
                {
                    "text": "current",
                    "document_id": "document",
                    "document_version": "current-version",
                    "version_order": version_order,
                    "active": False,
                    "is_document_head": True,
                    "indexed_at": 1.0,
                    "metadata": {"filename": "document.txt"},
                }
            ],
        )

        store.finalize_document_version(
            "document", "current-version", 1, version_order
        )

        active = store.get_active_document("document")
        assert active is not None
        assert active["document_version"] == "current-version"
    finally:
        store.close()
