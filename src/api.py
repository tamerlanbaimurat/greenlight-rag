"""FastAPI application for document ingestion and semantic search."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
from functools import lru_cache
import json
import logging
import mimetypes
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
from typing import Annotated

from fastapi import Depends, FastAPI, File, HTTPException, Query, Request, UploadFile, status
from fastapi.concurrency import run_in_threadpool
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse

from src.config import Settings, get_settings
from src.document_processor import extract_text_from_file
from src.embedding_service import (
    EmbeddingService,
    EmbeddingServiceError,
    create_embedding_service,
)
from src.ingestion_service import IngestionResult, IngestionService
from src.models import (
    HealthResponse,
    IndexFileRequest,
    IndexResponse,
    SearchRequest,
    SearchResponse,
    SearchResult,
)
from src.vector_store import (
    VectorStore,
    create_vector_store,
)


logger = logging.getLogger(__name__)
SUPPORTED_EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}
UPLOAD_READ_SIZE = 1024 * 1024
PREVIEW_MAX_CHARACTERS = 200_000
DOCUMENT_ID_PATTERN = re.compile(r"[0-9a-f]{64}")


@lru_cache(maxsize=1)
def get_embedding_service() -> EmbeddingService:
    """Return one process-wide embedding client and connection pool."""
    return create_embedding_service(settings=get_settings())


@lru_cache(maxsize=1)
def get_vector_store() -> VectorStore:
    """Return one process-wide Qdrant client."""
    settings = get_settings()
    return create_vector_store(
        settings.qdrant_host,
        settings.qdrant_port,
        settings.qdrant_collection_name,
        settings.qdrant_vectors_on_disk,
    )


@lru_cache(maxsize=1)
def get_ingestion_service() -> IngestionService:
    """Return the shared bounded ingestion pipeline."""
    settings = get_settings()
    return IngestionService(
        get_embedding_service(),
        get_vector_store(),
        chunk_size=settings.chunk_size,
        chunk_overlap=settings.chunk_overlap,
        batch_size=settings.embedding_batch_size,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Validate external services once and reuse clients for the app lifetime."""
    settings = get_settings()
    settings.document_storage_dir.mkdir(parents=True, exist_ok=True)
    embedding_service = get_embedding_service()
    vector_store = get_vector_store()
    try:
        await run_in_threadpool(
            vector_store.ensure_collection,
            embedding_service.get_dimension(),
            settings.collection_schema,
        )
        app.state.ingestion_semaphore = asyncio.Semaphore(
            settings.max_concurrent_ingestions
        )
        yield
    finally:
        embedding_service.close()
        vector_store.close()


settings = get_settings()
app = FastAPI(
    title="RAG Embedding Search API",
    description="Scalable semantic search over PDF, DOCX, text, and Markdown files",
    version="2.0.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=settings.cors_allow_credentials,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type", "Authorization"],
)


def _safe_filename(filename: str | None) -> str:
    """Drop client-supplied directory components from an upload name."""
    normalized = (filename or "").replace("\\", "/")
    safe_name = normalized.rsplit("/", 1)[-1].strip()
    if not safe_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="The upload must have a filename",
        )
    return safe_name


def _validate_extension(filename: str) -> str:
    extension = Path(filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        allowed = ", ".join(sorted(SUPPORTED_EXTENSIONS))
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unsupported file type. Allowed: {allowed}",
        )
    return extension


def _validate_document_id(document_id: str) -> str:
    """Reject identifiers that could be used to escape document storage."""
    if not DOCUMENT_ID_PATTERN.fullmatch(document_id):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document original not found",
        )
    return document_id


def _storage_paths(settings: Settings, document_id: str) -> tuple[Path, Path]:
    """Return the original-file and metadata paths for a validated identifier."""
    document_id = _validate_document_id(document_id)
    storage_dir = settings.document_storage_dir.expanduser()
    metadata_path = storage_dir / f"{document_id}.json"
    matches = list(storage_dir.glob(f"{document_id}.*"))
    originals = [path for path in matches if path != metadata_path and path.is_file()]
    if len(originals) != 1:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document original not found",
        )
    return originals[0], metadata_path


def _atomic_copy(source_path: str, destination: Path) -> None:
    """Copy a file into storage without exposing a partially written original."""
    destination.parent.mkdir(parents=True, exist_ok=True)
    temporary_path: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=destination.parent,
            prefix=f".{destination.name}.",
            delete=False,
        ) as temporary_file:
            temporary_path = temporary_file.name
            with open(source_path, "rb") as source_file:
                shutil.copyfileobj(source_file, temporary_file)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_path, destination)
    except Exception:
        if temporary_path:
            Path(temporary_path).unlink(missing_ok=True)
        raise


def _persist_original(
    source_path: str, filename: str, document_id: str, settings: Settings
) -> None:
    """Persist an uploaded original and its display metadata after indexing succeeds."""
    document_id = _validate_document_id(document_id)
    extension = _validate_extension(filename)
    storage_dir = settings.document_storage_dir.expanduser()
    destination = storage_dir / f"{document_id}{extension}"
    metadata_path = storage_dir / f"{document_id}.json"

    _atomic_copy(source_path, destination)
    metadata = {"filename": filename, "media_type": _media_type(destination)}
    metadata_temporary_path: str | None = None
    try:
        storage_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            dir=storage_dir,
            prefix=f".{metadata_path.name}.",
            delete=False,
        ) as metadata_file:
            metadata_temporary_path = metadata_file.name
            json.dump(metadata, metadata_file)
            metadata_file.flush()
            os.fsync(metadata_file.fileno())
        os.replace(metadata_temporary_path, metadata_path)
    except Exception:
        if metadata_temporary_path:
            Path(metadata_temporary_path).unlink(missing_ok=True)
        raise


def _media_type(path: Path) -> str:
    """Return the expected browser media type for a supported original."""
    return {
        ".pdf": "application/pdf",
        ".docx": (
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        ),
        ".txt": "text/plain; charset=utf-8",
        ".md": "text/markdown; charset=utf-8",
    }.get(
        path.suffix.lower(),
        mimetypes.guess_type(path.name)[0] or "application/octet-stream",
    )


def _stored_document_metadata(metadata_path: Path, original_path: Path) -> dict[str, str]:
    """Load display metadata while remaining compatible with existing originals."""
    metadata = {"filename": original_path.name, "media_type": _media_type(original_path)}
    try:
        saved_metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
    except (FileNotFoundError, json.JSONDecodeError, OSError):
        return metadata
    if isinstance(saved_metadata.get("filename"), str):
        metadata["filename"] = saved_metadata["filename"]
    if isinstance(saved_metadata.get("media_type"), str):
        metadata["media_type"] = saved_metadata["media_type"]
    return metadata


async def _save_upload(file: UploadFile, settings: Settings) -> tuple[str, str]:
    """Stream an upload to disk while enforcing the configured byte limit."""
    filename = _safe_filename(file.filename)
    extension = _validate_extension(filename)
    max_bytes = settings.max_file_size_mb * 1024 * 1024
    temp_path: str | None = None

    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=extension) as temp_file:
            temp_path = temp_file.name
            bytes_written = 0
            while chunk := await file.read(UPLOAD_READ_SIZE):
                bytes_written += len(chunk)
                if bytes_written > max_bytes:
                    raise HTTPException(
                        status_code=status.HTTP_413_CONTENT_TOO_LARGE,
                        detail=(
                            f"File exceeds the {settings.max_file_size_mb} MB limit"
                        ),
                    )
                temp_file.write(chunk)
        return temp_path, filename
    except Exception:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)
        raise
    finally:
        await file.close()


async def _index_upload(
    file: UploadFile,
    request: Request,
    settings: Settings,
    ingestion_service: IngestionService,
) -> IngestionResult:
    """Save, index, and always clean up one uploaded file."""
    temp_path: str | None = None
    try:
        async with request.app.state.ingestion_semaphore:
            temp_path, filename = await _save_upload(file, settings)
            result = await run_in_threadpool(
                ingestion_service.index_file,
                temp_path,
                filename,
                filename,
            )
            await run_in_threadpool(
                _persist_original,
                temp_path,
                filename,
                result.document_id,
                settings,
            )
            return result
    finally:
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _provider_error(error: Exception) -> HTTPException:
    logger.warning("Embedding provider request failed: %s", type(error).__name__)
    return HTTPException(
        status_code=status.HTTP_502_BAD_GATEWAY,
        detail="The embedding provider could not complete the request",
    )


def require_api_token(
    request: Request,
    settings: Annotated[Settings, Depends(get_settings)],
) -> None:
    """Require a shared bearer token when one is configured."""
    configured = settings.api_bearer_token
    if configured is None or not configured.get_secret_value().strip():
        return

    scheme, _, supplied = request.headers.get("Authorization", "").partition(" ")
    expected = configured.get_secret_value().strip()
    if scheme.lower() != "bearer" or not secrets.compare_digest(supplied, expected):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing API bearer token",
            headers={"WWW-Authenticate": "Bearer"},
        )


@app.get("/")
async def root() -> dict[str, object]:
    return {
        "message": "RAG Embedding Search API",
        "version": "2.0.0",
        "endpoints": {
            "health": "/health",
            "search": "/search",
            "upload": "/upload",
            "upload_batch": "/upload-batch",
            "documents": "/documents",
            "document_content": "/documents/{document_id}/content",
            "document_preview": "/documents/{document_id}/preview",
        },
    }


@app.get("/health", response_model=HealthResponse)
async def health_check(
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
) -> HealthResponse:
    try:
        collection_exists = await run_in_threadpool(vector_store.collection_exists)
        collection_info = (
            await run_in_threadpool(vector_store.get_collection_info)
            if collection_exists
            else None
        )
        return HealthResponse(
            status="healthy" if collection_exists else "degraded",
            collection_exists=collection_exists,
            collection_info=collection_info,
        )
    except Exception:
        logger.exception("Qdrant health check failed")
        return HealthResponse(
            status="unhealthy",
            collection_exists=False,
            collection_info=None,
        )


@app.get("/documents", dependencies=[Depends(require_api_token)])
async def list_documents(
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
) -> dict[str, object]:
    try:
        documents = await run_in_threadpool(vector_store.get_documents, limit)
        return {"success": True, "documents": documents, "count": len(documents)}
    except Exception as error:
        logger.exception("Failed to list documents")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="The document index is unavailable",
        ) from error


@app.get("/documents/{document_id}/content", dependencies=[Depends(require_api_token)])
async def get_document_content(
    document_id: str,
    settings: Annotated[Settings, Depends(get_settings)],
    download: bool = False,
) -> FileResponse:
    """Serve a persisted original inline, or as a download when requested."""
    original_path, metadata_path = _storage_paths(settings, document_id)
    metadata = _stored_document_metadata(metadata_path, original_path)
    return FileResponse(
        original_path,
        media_type=metadata["media_type"],
        filename=metadata["filename"],
        content_disposition_type="attachment" if download else "inline",
    )


@app.get("/documents/{document_id}/preview", dependencies=[Depends(require_api_token)])
async def get_document_preview(
    document_id: str,
    settings: Annotated[Settings, Depends(get_settings)],
    max_characters: Annotated[int, Query(ge=1, le=PREVIEW_MAX_CHARACTERS)] = 50_000,
) -> dict[str, object]:
    """Return bounded extracted text, including a readable DOCX fallback preview."""
    original_path, metadata_path = _storage_paths(settings, document_id)
    metadata = _stored_document_metadata(metadata_path, original_path)
    try:
        extracted_text = await run_in_threadpool(extract_text_from_file, str(original_path))
    except Exception as error:
        logger.exception("Preview extraction failed for document %s", document_id)
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="The stored document could not be converted to preview text",
        ) from error
    return {
        "document_id": document_id,
        "filename": metadata["filename"],
        "media_type": metadata["media_type"],
        "text": extracted_text[:max_characters],
        "truncated": len(extracted_text) > max_characters,
    }


@app.post(
    "/search",
    response_model=SearchResponse,
    dependencies=[Depends(require_api_token)],
)
async def search(
    request: SearchRequest,
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
) -> SearchResponse:
    try:
        query_vector = await run_in_threadpool(
            embedding_service.encode_single, request.query
        )
        results = await run_in_threadpool(
            vector_store.search,
            query_vector,
            request.limit,
            request.score_threshold,
        )
    except EmbeddingServiceError as error:
        raise _provider_error(error) from error
    except Exception as error:
        logger.exception("Search failed")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Search is temporarily unavailable",
        ) from error

    search_results = []
    for result in results:
        payload = result["payload"]
        metadata = dict(payload.get("metadata") or {})
        if payload.get("chunk_index") is not None:
            metadata["chunk_index"] = payload["chunk_index"]
        search_results.append(
            SearchResult(
                id=result["id"],
                score=result["score"],
                text=payload.get("text", ""),
                metadata=metadata,
            )
        )
    return SearchResponse(
        query=request.query,
        results=search_results,
        count=len(search_results),
    )


@app.post(
    "/index",
    response_model=IndexResponse,
    dependencies=[Depends(require_api_token)],
)
async def index_file(
    http_request: Request,
    request: IndexFileRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    ingestion_service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> IndexResponse:
    """Index a server-side path only when an explicit root is configured."""
    if not settings.allow_path_indexing or settings.index_root is None:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Server-side path indexing is disabled; use /upload or the CLI",
        )

    try:
        allowed_root = settings.index_root.expanduser().resolve(strict=True)
        file_path = Path(request.file_path).expanduser().resolve(strict=True)
        file_path.relative_to(allowed_root)
    except (FileNotFoundError, NotADirectoryError, ValueError) as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File path is invalid or outside INDEX_ROOT",
        ) from error

    if not file_path.is_file():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="File path does not point to a regular file",
        )
    _validate_extension(file_path.name)
    if file_path.stat().st_size > settings.max_file_size_mb * 1024 * 1024:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"File exceeds the {settings.max_file_size_mb} MB limit",
        )

    try:
        async with http_request.app.state.ingestion_semaphore:
            result = await run_in_threadpool(
                ingestion_service.index_file,
                str(file_path),
                file_path.name,
            )
            await run_in_threadpool(
                _persist_original,
                str(file_path),
                file_path.name,
                result.document_id,
                settings,
            )
    except EmbeddingServiceError as error:
        raise _provider_error(error) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error

    return IndexResponse(
        success=True,
        message=(
            "File unchanged; existing embeddings reused"
            if result.unchanged
            else "File indexed successfully"
        ),
        chunks_indexed=result.chunks_indexed,
        file_path=file_path.name,
        file_id=result.document_id,
        unchanged=result.unchanged,
    )


@app.post(
    "/upload",
    response_model=IndexResponse,
    dependencies=[Depends(require_api_token)],
)
async def upload_file(
    request: Request,
    file: Annotated[UploadFile, File()],
    settings: Annotated[Settings, Depends(get_settings)],
    ingestion_service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> IndexResponse:
    try:
        result = await _index_upload(file, request, settings, ingestion_service)
    except HTTPException:
        raise
    except EmbeddingServiceError as error:
        raise _provider_error(error) from error
    except ValueError as error:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(error),
        ) from error
    except Exception as error:
        logger.exception("Upload indexing failed")
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Upload indexing failed",
        ) from error

    return IndexResponse(
        success=True,
        message=(
            "File unchanged; existing embeddings reused"
            if result.unchanged
            else "File uploaded and indexed successfully"
        ),
        chunks_indexed=result.chunks_indexed,
        file_path=result.source_name,
        file_id=result.document_id,
        unchanged=result.unchanged,
    )


@app.post("/upload-batch", dependencies=[Depends(require_api_token)])
async def upload_batch(
    request: Request,
    files: Annotated[list[UploadFile], File()],
    settings: Annotated[Settings, Depends(get_settings)],
    ingestion_service: Annotated[IngestionService, Depends(get_ingestion_service)],
) -> dict[str, object]:
    if len(files) > settings.max_batch_files:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"A batch may contain at most {settings.max_batch_files} files",
        )

    async def process_one(file: UploadFile) -> dict[str, object]:
        filename = _safe_filename(file.filename)
        try:
            result = await _index_upload(file, request, settings, ingestion_service)
            return {
                "filename": result.source_name,
                "success": True,
                "chunks_indexed": result.chunks_indexed,
                "file_id": result.document_id,
                "unchanged": result.unchanged,
            }
        except HTTPException as error:
            return {"filename": filename, "success": False, "error": error.detail}
        except EmbeddingServiceError:
            return {
                "filename": filename,
                "success": False,
                "error": "Embedding provider request failed",
            }
        except ValueError as error:
            return {"filename": filename, "success": False, "error": str(error)}
        except Exception:
            logger.exception("Batch item failed: %s", filename)
            return {"filename": filename, "success": False, "error": "Indexing failed"}

    results = await asyncio.gather(*(process_one(file) for file in files))
    successful = sum(1 for result in results if result["success"])
    return {
        "success": successful == len(results),
        "message": (
            f"Processed {len(results)} files: {successful} successful, "
            f"{len(results) - successful} failed"
        ),
        "results": results,
    }
