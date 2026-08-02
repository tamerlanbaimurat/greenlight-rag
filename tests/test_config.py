"""Tests for settings validation."""

import pytest
from pydantic import ValidationError

from src.config import Settings
from src.embedding_service import EmbeddingConfigurationError, create_embedding_service


def test_settings_accepts_valid_chunking_and_api_key():
    settings = Settings(
        embedding_api_key="test-key",
        embedding_model_name="text-embedding-3-small",
        chunk_size=100,
        chunk_overlap=25,
    )

    assert settings.embedding_model_name == "text-embedding-3-small"
    assert settings.embedding_api_key.get_secret_value() == "test-key"


def test_settings_is_importable_without_an_embedding_key(monkeypatch):
    for variable in ("EMBEDDING_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(variable, raising=False)
    settings = Settings(_env_file=None)

    assert settings.selected_embedding_api_key is None


@pytest.mark.parametrize(
    "provider, expected_key",
    [("openai", "openai-key"), ("openrouter", "openrouter-key")],
)
def test_settings_selects_only_the_configured_provider_key(provider, expected_key):
    settings = Settings(
        _env_file=None,
        embedding_provider=provider,
        openai_api_key="openai-key",
        openrouter_api_key="openrouter-key",
    )

    assert settings.selected_embedding_api_key.get_secret_value() == expected_key


@pytest.mark.parametrize(
    "provider, expected_key",
    [("openai", "openai-key"), ("openrouter", "openrouter-key")],
)
def test_factory_never_passes_the_other_provider_key(monkeypatch, provider, expected_key):
    captured = {}

    def fake_embedding_service(**kwargs):
        captured.update(kwargs)
        return object()

    monkeypatch.setattr("src.embedding_service.EmbeddingService", fake_embedding_service)
    settings = Settings(
        _env_file=None,
        embedding_provider=provider,
        openai_api_key="openai-key",
        openrouter_api_key="openrouter-key",
    )

    create_embedding_service(settings=settings)

    assert captured["provider"] == provider
    assert captured["api_key"] == expected_key


@pytest.mark.parametrize("provider", ["openai", "openrouter"])
def test_generic_embedding_key_overrides_provider_key(provider):
    settings = Settings(
        _env_file=None,
        embedding_provider=provider,
        embedding_api_key="generic-key",
        openai_api_key="openai-key",
        openrouter_api_key="openrouter-key",
    )

    assert settings.selected_embedding_api_key.get_secret_value() == "generic-key"


def test_factory_requires_a_key_only_when_service_is_created(monkeypatch):
    for variable in ("EMBEDDING_API_KEY", "OPENAI_API_KEY", "OPENROUTER_API_KEY"):
        monkeypatch.delenv(variable, raising=False)
    settings = Settings(_env_file=None)

    with pytest.raises(EmbeddingConfigurationError, match="API key is required"):
        create_embedding_service(settings=settings)


@pytest.mark.parametrize("chunk_size, overlap", [(10, 10), (10, 11)])
def test_settings_rejects_non_advancing_chunk_configuration(chunk_size, overlap):
    with pytest.raises(ValidationError, match="CHUNK_OVERLAP must be smaller"):
        Settings(
            embedding_api_key="test-key",
            chunk_size=chunk_size,
            chunk_overlap=overlap,
        )
