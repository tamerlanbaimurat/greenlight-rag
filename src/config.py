"""Configuration management using Pydantic settings."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings loaded from environment variables."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Qdrant Configuration
    qdrant_host: str = "localhost"
    qdrant_port: int = 6333
    qdrant_collection_name: str = "file_embeddings"

    # Embedding Model Configuration
    embedding_model_name: str = "Qwen/Qwen3-Embedding-0.6B"
    embedding_dimension: int = 896

    # API Configuration
    api_host: str = "0.0.0.0"
    api_port: int = 8000

    # File Processing
    max_file_size_mb: int = 50
    chunk_size: int = 512
    chunk_overlap: int = 50


def get_settings() -> Settings:
    """Get application settings instance."""
    return Settings()

