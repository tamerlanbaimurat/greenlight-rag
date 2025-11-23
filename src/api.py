"""FastAPI application for semantic search API."""

import os
import tempfile
import hashlib
import time
from typing import Annotated, List
from concurrent.futures import ThreadPoolExecutor, as_completed
from fastapi import FastAPI, Depends, HTTPException, status, UploadFile, File
from fastapi.middleware.cors import CORSMiddleware

from src.config import Settings, get_settings
from src.embedding_service import EmbeddingService, create_embedding_service
from src.vector_store import VectorStore, create_vector_store
from src.document_processor import (
    process_file,
    validate_file_size,
    extract_text_from_file,
)
from src.models import (
    SearchRequest,
    SearchResponse,
    SearchResult,
    IndexFileRequest,
    IndexResponse,
    HealthResponse,
    ErrorResponse,
)


app = FastAPI(
    title="RAG Embedding Search API",
    description="Semantic search API for file server using embeddings",
    version="1.0.0",
)

# Add CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


def get_embedding_service(
    settings: Annotated[Settings, Depends(get_settings)]
) -> EmbeddingService:
    """Dependency to get embedding service instance."""
    return create_embedding_service(settings.embedding_model_name)


def get_vector_store(
    settings: Annotated[Settings, Depends(get_settings)]
) -> VectorStore:
    """Dependency to get vector store instance."""
    return create_vector_store(
        settings.qdrant_host,
        settings.qdrant_port,
        settings.qdrant_collection_name,
    )


@app.on_event("startup")
async def startup_event():
    """Initialize the application on startup."""
    settings = get_settings()
    embedding_service = get_embedding_service(settings)
    vector_store = get_vector_store(settings)
    
    # Ensure collection exists
    if not vector_store.collection_exists():
        dimension = embedding_service.get_dimension()
        vector_store.create_collection(dimension)


@app.get("/", response_model=dict)
async def root():
    """Root endpoint."""
    return {
        "message": "RAG Embedding Search API",
        "version": "1.0.0",
        "endpoints": {
            "health": "/health",
            "search": "/search",
            "index": "/index",
        },
    }


@app.get("/health", response_model=HealthResponse)
async def health_check(
    vector_store: Annotated[VectorStore, Depends(get_vector_store)]
):
    """Check API health and collection status."""
    collection_exists = vector_store.collection_exists()
    collection_info = None
    
    if collection_exists:
        try:
            collection_info = vector_store.get_collection_info()
        except Exception:
            pass
    
    return HealthResponse(
        status="healthy",
        collection_exists=collection_exists,
        collection_info=collection_info,
    )


@app.get("/documents")
async def list_documents(
    vector_store: Annotated[VectorStore, Depends(get_vector_store)]
):
    """List all indexed documents."""
    try:
        if not vector_store.collection_exists():
            return {
                "success": True,
                "documents": [],
                "count": 0,
            }
        
        documents = vector_store.get_all_documents()
        
        return {
            "success": True,
            "documents": documents,
            "count": len(documents),
        }
    
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Failed to list documents: {str(e)}",
        )


@app.post("/search", response_model=SearchResponse)
async def search(
    request: SearchRequest,
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
):
    """Perform semantic search on indexed documents."""
    try:
        # Generate query embedding
        query_vector = embedding_service.encode_single(request.query)
        
        # Search in vector store
        results = vector_store.search(
            query_vector=query_vector,
            limit=request.limit,
            score_threshold=request.score_threshold,
        )
        
        # Format results
        search_results = [
            SearchResult(
                id=result["id"],
                score=result["score"],
                text=result["payload"].get("text", ""),
                metadata=result["payload"].get("metadata", {}),
            )
            for result in results
        ]
        
        return SearchResponse(
            query=request.query,
            results=search_results,
            count=len(search_results),
        )
    
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Search failed: {str(e)}",
        )


@app.post("/index", response_model=IndexResponse)
async def index_file(
    request: IndexFileRequest,
    settings: Annotated[Settings, Depends(get_settings)],
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)],
    vector_store: Annotated[VectorStore, Depends(get_vector_store)],
):
    """Index a file for semantic search."""
    try:
        # Validate file size
        if not validate_file_size(request.file_path, settings.max_file_size_mb):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File size exceeds {settings.max_file_size_mb}MB limit",
            )
        
        # Process file into chunks
        chunks = process_file(
            request.file_path,
            settings.chunk_size,
            settings.chunk_overlap,
        )
        
        if not chunks:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="No content extracted from file",
            )
        
        # Generate embeddings
        texts = [chunk["text"] for chunk in chunks]
        embeddings = embedding_service.encode(texts)
        
        # Prepare data for vector store
        base_id = int(hashlib.md5(request.file_path.encode()).hexdigest()[:8], 16)
        ids = [base_id + idx for idx in range(len(chunks))]
        
        payloads = [
            {
                "text": chunk["text"],
                "chunk_index": chunk["chunk_index"],
                "metadata": chunk["metadata"],
                "indexed_at": time.time(),
            }
            for chunk in chunks
        ]
        
        # Add to vector store
        vector_store.add_points(ids, embeddings, payloads)
        
        return IndexResponse(
            success=True,
            message="File indexed successfully",
            chunks_indexed=len(chunks),
            file_path=request.file_path,
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Indexing failed: {str(e)}",
        )


def _process_file_to_chunks(
    file_content: bytes,
    filename: str,
    file_ext: str,
    settings: Settings,
) -> tuple:
    """Process a single file and return chunks without embeddings.
    
    Returns:
        Tuple of (chunks, file_id, error_message)
    """
    temp_file_path = None
    try:
        # Create temporary file
        with tempfile.NamedTemporaryFile(delete=False, suffix=file_ext) as temp_file:
            temp_file.write(file_content)
            temp_file_path = temp_file.name
        
        # Validate file size
        file_size_mb = len(file_content) / (1024 * 1024)
        if file_size_mb > settings.max_file_size_mb:
            return None, None, f"File size ({file_size_mb:.2f}MB) exceeds {settings.max_file_size_mb}MB limit"
        
        # Process file into chunks
        chunks = process_file(
            temp_file_path,
            settings.chunk_size,
            settings.chunk_overlap,
        )
        
        if not chunks:
            return None, None, "No content extracted from file"
        
        # Generate file ID
        file_id = hashlib.md5(f"{filename}{time.time()}".encode()).hexdigest()
        
        return chunks, file_id, None
        
    except Exception as e:
        return None, None, str(e)
    finally:
        # Clean up temporary file
        if temp_file_path and os.path.exists(temp_file_path):
            os.unlink(temp_file_path)


@app.post("/upload", response_model=IndexResponse)
async def upload_file(
    file: UploadFile = File(...),
    settings: Annotated[Settings, Depends(get_settings)] = None,
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)] = None,
    vector_store: Annotated[VectorStore, Depends(get_vector_store)] = None,
):
    """Upload and index a file for semantic search."""
    try:
        # Validate file extension
        allowed_extensions = ['.pdf', '.docx', '.txt', '.md']
        file_ext = os.path.splitext(file.filename)[1].lower()
        
        if file_ext not in allowed_extensions:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"File type not supported. Allowed: {', '.join(allowed_extensions)}",
            )
        
        # Read file content
        content = await file.read()
        
        # Process file to chunks
        chunks, file_id, error = _process_file_to_chunks(
            content, file.filename, file_ext, settings
        )
        
        if error:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=error,
            )
        
        # Generate embeddings
        texts = [chunk["text"] for chunk in chunks]
        embeddings = embedding_service.encode(texts)
        
        # Prepare data for vector store
        base_id = int(file_id[:8], 16)
        ids = [base_id + idx for idx in range(len(chunks))]
        
        payloads = [
            {
                "text": chunk["text"],
                "chunk_index": chunk["chunk_index"],
                "metadata": {
                    **chunk["metadata"],
                    "file_name": file.filename,
                    "file_id": file_id,
                },
                "indexed_at": time.time(),
            }
            for chunk in chunks
        ]
        
        # Add to vector store
        vector_store.add_points(ids, embeddings, payloads)
        
        return IndexResponse(
            success=True,
            message="File uploaded and indexed successfully",
            chunks_indexed=len(chunks),
            file_path=file.filename,
            file_id=file_id,
        )
    
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Upload and indexing failed: {str(e)}",
        )


@app.post("/upload-batch")
async def upload_batch(
    files: List[UploadFile] = File(...),
    settings: Annotated[Settings, Depends(get_settings)] = None,
    embedding_service: Annotated[EmbeddingService, Depends(get_embedding_service)] = None,
    vector_store: Annotated[VectorStore, Depends(get_vector_store)] = None,
):
    """Upload and index multiple files in parallel for semantic search."""
    try:
        allowed_extensions = ['.pdf', '.docx', '.txt', '.md']
        results = []
        
        # Read all files first
        file_data = []
        for file in files:
            file_ext = os.path.splitext(file.filename)[1].lower()
            
            if file_ext not in allowed_extensions:
                results.append({
                    "filename": file.filename,
                    "success": False,
                    "error": f"File type not supported. Allowed: {', '.join(allowed_extensions)}",
                })
                continue
            
            content = await file.read()
            file_data.append((content, file.filename, file_ext))
        
        # Process files to chunks in parallel (PDF extraction is CPU intensive)
        file_chunks_map = {}
        with ThreadPoolExecutor(max_workers=4) as executor:
            future_to_file = {
                executor.submit(
                    _process_file_to_chunks,
                    content,
                    filename,
                    file_ext,
                    settings
                ): filename
                for content, filename, file_ext in file_data
            }
            
            for future in as_completed(future_to_file):
                filename = future_to_file[future]
                try:
                    chunks, file_id, error = future.result()
                    
                    if error:
                        results.append({
                            "filename": filename,
                            "success": False,
                            "error": error,
                        })
                    else:
                        file_chunks_map[filename] = (chunks, file_id)
                    
                except Exception as e:
                    results.append({
                        "filename": filename,
                        "success": False,
                        "error": str(e),
                    })
        
        # Generate embeddings for all files (sequentially to avoid threading issues with PyTorch)
        for filename, (chunks, file_id) in file_chunks_map.items():
            try:
                # Generate embeddings
                texts = [chunk["text"] for chunk in chunks]
                embeddings = embedding_service.encode(texts)
                
                # Prepare data for vector store
                base_id = int(file_id[:8], 16)
                ids = [base_id + idx for idx in range(len(chunks))]
                
                payloads = [
                    {
                        "text": chunk["text"],
                        "chunk_index": chunk["chunk_index"],
                        "metadata": {
                            **chunk["metadata"],
                            "file_name": filename,
                            "file_id": file_id,
                        },
                        "indexed_at": time.time(),
                    }
                    for chunk in chunks
                ]
                
                # Add to vector store
                vector_store.add_points(ids, embeddings, payloads)
                
                results.append({
                    "filename": filename,
                    "success": True,
                    "chunks_indexed": len(chunks),
                    "file_id": file_id,
                })
                
            except Exception as e:
                results.append({
                    "filename": filename,
                    "success": False,
                    "error": str(e),
                })
        
        successful = sum(1 for r in results if r.get("success", False))
        failed = len(results) - successful
        
        return {
            "success": True,
            "message": f"Processed {len(results)} files: {successful} successful, {failed} failed",
            "results": results,
        }
    
    except Exception as e:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Batch upload failed: {str(e)}",
        )

