"""Unit tests for the Qdrant adapter without a running Qdrant server."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src.vector_store import CollectionSchemaMismatchError, VectorStore


def make_store(client: Mock) -> VectorStore:
    store = VectorStore.__new__(VectorStore)
    store.collection_name = "test_collection"
    store.vectors_on_disk = True
    store._client = client
    return store


def test_add_points_rejects_misaligned_inputs():
    store = make_store(Mock())

    with pytest.raises(ValueError, match="equal lengths"):
        store.add_points(["one"], [[0.1, 0.2]], [])


def test_add_points_builds_one_point_per_input():
    client = Mock()
    store = make_store(client)

    store.add_points(
        ["one", "two"],
        [[0.1, 0.2], [0.3, 0.4]],
        [{"text": "first"}, {"text": "second"}],
    )

    points = client.upsert.call_args.kwargs["points"]
    assert [point.id for point in points] == ["one", "two"]
    assert [point.payload["text"] for point in points] == ["first", "second"]


def test_validate_schema_rejects_wrong_dimension():
    client = Mock()
    client.get_collection.return_value = SimpleNamespace(
        config=SimpleNamespace(
            params=SimpleNamespace(vectors=SimpleNamespace(size=3)),
            metadata={"embedding_model": "model-a"},
        )
    )
    store = make_store(client)

    with pytest.raises(CollectionSchemaMismatchError, match="dimension 3"):
        store.validate_schema(4, {"embedding_model": "model-a"})


def test_validate_schema_rejects_different_model():
    client = Mock()
    client.get_collection.return_value = SimpleNamespace(
        config=SimpleNamespace(
            params=SimpleNamespace(vectors=SimpleNamespace(size=3)),
            metadata={"embedding_model": "model-a"},
        )
    )
    store = make_store(client)

    with pytest.raises(CollectionSchemaMismatchError, match="embedding_model"):
        store.validate_schema(3, {"embedding_model": "model-b"})


def test_create_collection_accepts_compatible_concurrent_creator():
    client = Mock()
    client.collection_exists.side_effect = [False, True]
    client.create_collection.side_effect = RuntimeError("already exists")
    store = make_store(client)
    store.validate_schema = Mock()

    store.create_collection(3, schema_metadata={"schema_version": 2})

    store.validate_schema.assert_called_once_with(3, {"schema_version": 2})
    assert client.create_payload_index.call_count == 6


def test_get_documents_reads_only_document_heads():
    client = Mock()
    client.scroll.return_value = (
        [
            SimpleNamespace(
                id="point-id",
                payload={
                    "document_id": "doc-id",
                    "document_chunk_count": 4,
                    "indexed_at": 10.0,
                    "metadata": {"filename": "guide.pdf", "size_bytes": 42},
                },
            )
        ],
        None,
    )
    store = make_store(client)

    documents = store.get_documents(limit=25)

    assert documents == [
        {
            "id": "doc-id",
            "name": "guide.pdf",
            "chunks": 4,
            "indexed_at": 10.0,
            "size_bytes": 42,
        }
    ]
    assert client.scroll.call_args.kwargs["limit"] == 25
    assert client.scroll.call_args.kwargs["order_by"].key == "indexed_at"
    conditions = client.scroll.call_args.kwargs["scroll_filter"].must
    assert {condition.key for condition in conditions} == {"active", "is_document_head"}


def test_get_active_document_returns_head_payload():
    client = Mock()
    payload = {
        "document_id": "doc-id",
        "document_version": "version-id",
        "content_sha256": "hash",
    }
    client.scroll.return_value = ([SimpleNamespace(payload=payload)], None)
    store = make_store(client)

    assert store.get_active_document("doc-id") == payload
    conditions = client.scroll.call_args.kwargs["scroll_filter"].must
    assert {condition.key for condition in conditions} == {
        "document_id",
        "active",
        "is_document_head",
    }


def test_search_filters_out_inactive_versions():
    client = Mock()
    client.query_points.return_value = SimpleNamespace(points=[])
    store = make_store(client)

    store.search([0.1, 0.2])

    conditions = client.query_points.call_args.kwargs["query_filter"].must
    assert len(conditions) == 1
    assert conditions[0].key == "active"
    assert conditions[0].match.value is True


def test_finalize_activates_new_version_and_removes_prior_versions():
    client = Mock()
    store = make_store(client)

    store.finalize_document_version("document", "version", 3, 42)

    assert client.set_payload.call_count == 2
    assert client.set_payload.call_args_list[0].kwargs["payload"] == {"active": True}
    assert client.set_payload.call_args_list[1].kwargs["payload"] == {"document_chunk_count": 3}
    delete_filter = client.delete.call_args.kwargs["points_selector"]
    assert delete_filter.must[0].key == "document_id"
    assert delete_filter.must[1].key == "version_order"
    assert delete_filter.must[1].range.lt == 42
    assert delete_filter.must_not[0].key == "document_version"
    assert delete_filter.must_not[0].match.value == "version"
