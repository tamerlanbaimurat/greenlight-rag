"""Focused API behavior tests with no external services."""

from io import BytesIO
import os

from docx import Document
from fastapi import HTTPException, UploadFile
from fastapi.testclient import TestClient
import pytest
from starlette.requests import Request

from src.api import (
    _safe_filename,
    _save_upload,
    _persist_original,
    _storage_paths,
    _validate_extension,
    app,
    get_embedding_service,
    get_settings,
    get_vector_store,
    require_api_token,
    search,
)
from src.config import Settings
from src.models import SearchRequest


def test_safe_filename_removes_client_paths():
    assert _safe_filename("../../private/notes.txt") == "notes.txt"
    assert _safe_filename(r"C:\Users\person\notes.txt") == "notes.txt"


def test_validate_extension_rejects_executable_upload():
    with pytest.raises(HTTPException) as captured:
        _validate_extension("payload.exe")

    assert captured.value.status_code == 400


@pytest.mark.asyncio
async def test_save_upload_streams_to_a_temporary_file():
    upload = UploadFile(filename="notes.txt", file=BytesIO(b"hello world"))
    settings = Settings(_env_file=None, max_file_size_mb=1)

    temp_path, filename = await _save_upload(upload, settings)
    try:
        assert filename == "notes.txt"
        with open(temp_path, "rb") as saved_file:
            assert saved_file.read() == b"hello world"
    finally:
        os.unlink(temp_path)


@pytest.mark.asyncio
async def test_save_upload_rejects_files_over_the_limit():
    upload = UploadFile(
        filename="large.txt",
        file=BytesIO(b"x" * (1024 * 1024 + 1)),
    )
    settings = Settings(_env_file=None, max_file_size_mb=1)

    with pytest.raises(HTTPException) as captured:
        await _save_upload(upload, settings)

    assert captured.value.status_code == 413


def test_optional_api_token_rejects_wrong_credentials():
    request = Request(
        {"type": "http", "headers": [(b"authorization", b"Bearer wrong")]}
    )
    settings = Settings(_env_file=None, api_bearer_token="correct")

    with pytest.raises(HTTPException) as captured:
        require_api_token(request, settings)

    assert captured.value.status_code == 401


def test_optional_api_token_accepts_matching_credentials():
    request = Request(
        {"type": "http", "headers": [(b"authorization", b"Bearer correct")]}
    )
    settings = Settings(_env_file=None, api_bearer_token="correct")

    assert require_api_token(request, settings) is None


@pytest.mark.asyncio
async def test_search_runs_embedding_and_vector_calls_offline():
    class FakeEmbeddingService:
        def encode_single(self, text):
            assert text == "needle"
            return [0.1, 0.2]

    class FakeVectorStore:
        def search(self, vector, limit, threshold):
            assert vector == [0.1, 0.2]
            assert (limit, threshold) == (3, 0.4)
            return [
                {
                    "id": "chunk-id",
                    "score": 0.9,
                    "payload": {
                        "text": "matching text",
                        "chunk_index": 7,
                        "metadata": {"filename": "notes.txt"},
                    },
                }
            ]

    response = await search(
        SearchRequest(query=" needle ", limit=3, score_threshold=0.4),
        FakeEmbeddingService(),
        FakeVectorStore(),
    )

    assert response.count == 1
    assert response.results[0].metadata["filename"] == "notes.txt"
    assert response.results[0].metadata["chunk_index"] == 7


def test_search_http_contract_uses_current_fastapi_stack():
    class FakeEmbeddingService:
        def encode_single(self, _text):
            return [0.1, 0.2]

    class FakeVectorStore:
        def search(self, _vector, _limit, _threshold):
            return []

    app.dependency_overrides[get_settings] = lambda: Settings(_env_file=None)
    app.dependency_overrides[get_embedding_service] = FakeEmbeddingService
    app.dependency_overrides[get_vector_store] = FakeVectorStore
    try:
        response = TestClient(app).post(
            "/search",
            json={"query": "needle", "limit": 3, "score_threshold": 0.4},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json() == {"query": "needle", "results": [], "count": 0}


def test_document_content_and_text_preview_use_persisted_original(tmp_path):
    document_id = "a" * 64
    original = tmp_path / "source.txt"
    original.write_text("hello preview world", encoding="utf-8")
    settings = Settings(_env_file=None, document_storage_dir=tmp_path / "stored")
    _persist_original(str(original), "notes.txt", document_id, settings)

    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        content = client.get(f"/documents/{document_id}/content")
        download = client.get(f"/documents/{document_id}/content?download=true")
        preview = client.get(f"/documents/{document_id}/preview?max_characters=5")
    finally:
        app.dependency_overrides.clear()

    assert content.status_code == 200
    assert content.content == b"hello preview world"
    assert content.headers["content-type"].startswith("text/plain")
    assert content.headers["content-disposition"].startswith("inline")
    assert download.headers["content-disposition"].startswith("attachment")
    assert preview.json() == {
        "document_id": document_id,
        "filename": "notes.txt",
        "media_type": "text/plain; charset=utf-8",
        "text": "hello",
        "truncated": True,
    }


def test_document_original_endpoints_reject_invalid_or_missing_ids(tmp_path):
    settings = Settings(_env_file=None, document_storage_dir=tmp_path / "stored")
    app.dependency_overrides[get_settings] = lambda: settings
    try:
        client = TestClient(app)
        invalid = client.get("/documents/not-an-id/content")
        missing = client.get(f"/documents/{'b' * 64}/preview")
    finally:
        app.dependency_overrides.clear()

    assert invalid.status_code == 404
    assert missing.status_code == 404


def test_document_preview_extracts_readable_docx_text(tmp_path):
    document_id = "d" * 64
    original = tmp_path / "source.docx"
    document = Document()
    document.add_paragraph("Word preview text")
    document.save(original)
    settings = Settings(_env_file=None, document_storage_dir=tmp_path / "stored")
    _persist_original(str(original), "report.docx", document_id, settings)

    app.dependency_overrides[get_settings] = lambda: settings
    try:
        preview = TestClient(app).get(f"/documents/{document_id}/preview")
    finally:
        app.dependency_overrides.clear()

    assert preview.status_code == 200
    assert preview.json()["filename"] == "report.docx"
    assert preview.json()["text"] == "Word preview text"


def test_persist_original_replaces_the_stable_document_copy(tmp_path):
    document_id = "c" * 64
    source = tmp_path / "source.txt"
    settings = Settings(_env_file=None, document_storage_dir=tmp_path / "stored")

    source.write_text("first version", encoding="utf-8")
    _persist_original(str(source), "notes.txt", document_id, settings)
    source.write_text("updated version", encoding="utf-8")
    _persist_original(str(source), "notes.txt", document_id, settings)

    stored_path, _ = _storage_paths(settings, document_id)
    assert stored_path.read_text(encoding="utf-8") == "updated version"
