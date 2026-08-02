"""Pydantic models for the public API."""

from typing import Any

from pydantic import BaseModel, Field, field_validator


class SearchRequest(BaseModel):
    """Request model for semantic search."""

    query: str = Field(..., description="Search query text", min_length=1)
    limit: int = Field(10, description="Maximum number of results", ge=1, le=100)
    score_threshold: float | None = Field(
        None, description="Minimum similarity score", ge=0.0, le=1.0
    )

    @field_validator("query")
    @classmethod
    def query_must_not_be_blank(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Search query cannot be blank")
        return value


class SearchResult(BaseModel):
    """Single search result."""

    id: str | int = Field(..., description="Chunk ID")
    score: float = Field(..., description="Similarity score")
    text: str = Field(..., description="Document text content")
    metadata: dict[str, Any] = Field(..., description="Document metadata")


class SearchResponse(BaseModel):
    """Response model for search results."""

    query: str = Field(..., description="Original query")
    results: list[SearchResult] = Field(..., description="List of search results")
    count: int = Field(..., description="Number of results returned")


class IndexFileRequest(BaseModel):
    """Request model for indexing a file."""

    file_path: str = Field(..., description="Path to the file to index")


class IndexResponse(BaseModel):
    """Response model for indexing operation."""

    success: bool = Field(..., description="Whether indexing was successful")
    message: str = Field(..., description="Status message")
    chunks_indexed: int = Field(..., description="Number of chunks indexed")
    file_path: str = Field(..., description="Path of the indexed file")
    file_id: str | None = Field(None, description="Stable document identifier")
    unchanged: bool = Field(False, description="Whether an unchanged file was skipped")


class HealthResponse(BaseModel):
    """Response model for health check."""

    status: str = Field(..., description="Service status")
    collection_exists: bool = Field(..., description="Whether collection exists")
    collection_info: dict[str, Any] | None = Field(
        None, description="Collection information"
    )


class ErrorResponse(BaseModel):
    """Response model for errors."""

    error: str = Field(..., description="Error message")
    detail: str | None = Field(None, description="Detailed error information")
