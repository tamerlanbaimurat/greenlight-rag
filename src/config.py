"""Configuration management using Pydantic settings."""

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        populate_by_name=True,
    )

    # Qdrant Configuration
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection_name: str = "file_embeddings_v2"
    qdrant_vectors_on_disk: bool = True

    # Embedding Model Configuration
    embedding_provider: Literal["openai", "openrouter"] = "openai"
    embedding_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    openrouter_api_key: SecretStr | None = None
    embedding_base_url: str | None = None
    embedding_model_name: str = "text-embedding-3-small"
    embedding_dimension: int = Field(default=1536, gt=0)
    embedding_batch_size: int = Field(default=128, gt=0, le=2048)
    embedding_timeout_seconds: float = Field(default=30.0, gt=0, le=300)
    embedding_max_retries: int = Field(default=3, ge=0, le=10)

    # API Configuration
    api_host: str = "127.0.0.1"
    api_port: int = 8000
    api_reload: bool = False
    api_bearer_token: SecretStr | None = None
    cors_allowed_origins: str = "http://localhost:3000,http://localhost:5173"
    cors_allow_credentials: bool = False
    allow_path_indexing: bool = False
    index_root: Path | None = None
    max_batch_files: int = Field(default=20, gt=0, le=100)
    max_concurrent_ingestions: int = Field(default=2, gt=0, le=16)
    document_storage_dir: Path = Path("document_storage")

    # File Processing
    max_file_size_mb: int = Field(default=50, gt=0)
    chunk_size: int = Field(default=2000, gt=0)
    chunk_overlap: int = Field(default=200, ge=0)

    @model_validator(mode="after")
    def validate_chunk_settings(self) -> "Settings":
        """Ensure chunking can always advance through a document."""
        if self.chunk_overlap >= self.chunk_size:
            raise ValueError("CHUNK_OVERLAP must be smaller than CHUNK_SIZE")
        if self.allow_path_indexing and self.index_root is None:
            raise ValueError("INDEX_ROOT is required when ALLOW_PATH_INDEXING=true")
        return self

    @property
    def cors_origins(self) -> list[str]:
        """Return normalized browser origins for FastAPI's CORS middleware."""
        return [
            origin.strip()
            for origin in self.cors_allowed_origins.split(",")
            if origin.strip()
        ]

    @property
    def collection_schema(self) -> dict[str, str | int]:
        """Describe the immutable settings that produced collection vectors."""
        return {
            "schema_version": 2,
            "embedding_provider": self.embedding_provider,
            "embedding_model": self.embedding_model_name,
            "embedding_dimension": self.embedding_dimension,
            "chunk_size": self.chunk_size,
            "chunk_overlap": self.chunk_overlap,
            "vectors_on_disk": str(self.qdrant_vectors_on_disk).lower(),
        }

    @property
    def selected_embedding_api_key(self) -> SecretStr | None:
        """Select only the generic override or the configured provider's key."""
        provider_key = (
            self.openai_api_key
            if self.embedding_provider == "openai"
            else self.openrouter_api_key
        )
        for candidate in (self.embedding_api_key, provider_key):
            if candidate is not None and candidate.get_secret_value().strip():
                return SecretStr(candidate.get_secret_value().strip())
        return None


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Get application settings instance."""
    return Settings()
