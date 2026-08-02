"""OpenAI-compatible embedding service for hosted embedding providers."""

from __future__ import annotations

from collections import OrderedDict
from threading import Lock
import time
from typing import Any, Sequence

import httpx

from src.config import Settings, get_settings


class EmbeddingServiceError(RuntimeError):
    """Raised when an embedding request cannot safely produce valid vectors."""


class EmbeddingConfigurationError(EmbeddingServiceError):
    """Raised when embedding provider settings are invalid."""


class EmbeddingService:
    """Generate embeddings through an OpenAI-compatible HTTP API."""

    _DEFAULT_BASE_URLS = {
        "openai": "https://api.openai.com/v1",
        "openrouter": "https://openrouter.ai/api/v1",
    }
    _RETRYABLE_STATUS_CODES = {429, 500, 502, 503, 504}

    def __init__(
        self,
        *,
        provider: str,
        api_key: str,
        model_name: str,
        dimension: int,
        batch_size: int,
        timeout_seconds: float,
        max_retries: int,
        base_url: str | None = None,
        client: httpx.Client | None = None,
    ):
        """Create a hosted embedding client.

        ``client`` is injectable for tests and should be closed by callers that
        create short-lived services. Application services should be cached for
        the application lifetime.
        """
        if provider not in self._DEFAULT_BASE_URLS:
            raise EmbeddingConfigurationError(
                "EMBEDDING_PROVIDER must be either 'openai' or 'openrouter'"
            )
        if not api_key:
            raise EmbeddingConfigurationError("An embedding API key is required")
        if not model_name:
            raise EmbeddingConfigurationError("EMBEDDING_MODEL_NAME is required")
        if dimension <= 0 or batch_size <= 0 or timeout_seconds <= 0 or max_retries < 0:
            raise EmbeddingConfigurationError("Embedding settings contain an invalid limit")

        resolved_base_url = (base_url or self._DEFAULT_BASE_URLS[provider]).rstrip("/")
        if not resolved_base_url.startswith(("https://", "http://")):
            raise EmbeddingConfigurationError("EMBEDDING_BASE_URL must be an HTTP(S) URL")

        self._provider = provider
        self._model_name = model_name
        self._dimension = dimension
        self._batch_size = batch_size
        self._max_retries = max_retries
        self._query_cache: OrderedDict[str, tuple[float, ...]] = OrderedDict()
        self._query_cache_lock = Lock()
        self._owns_client = client is None
        self._client = client or httpx.Client(
            base_url=resolved_base_url,
            timeout=httpx.Timeout(timeout_seconds),
            headers={"Authorization": f"Bearer {api_key}"},
        )

    def close(self) -> None:
        """Close the underlying HTTP client when this service is no longer used."""
        if self._owns_client:
            self._client.close()

    def encode(
        self,
        texts: Sequence[str],
        batch_size: int | None = None,
        show_progress: bool = False,
    ) -> list[list[float]]:
        """Embed text in bounded batches while preserving input order.

        ``show_progress`` remains accepted for CLI compatibility; hosted APIs do
        not expose a progress bar per request.
        """
        del show_progress
        if not texts:
            return []
        if any(not isinstance(text, str) for text in texts):
            raise EmbeddingServiceError("Embedding inputs must all be strings")

        resolved_batch_size = batch_size or self._batch_size
        if resolved_batch_size <= 0:
            raise EmbeddingServiceError("Embedding batch size must be greater than zero")

        embeddings: list[list[float]] = []
        for start in range(0, len(texts), resolved_batch_size):
            batch = list(texts[start : start + resolved_batch_size])
            embeddings.extend(self._encode_batch(batch))
        return embeddings

    def encode_single(self, text: str) -> list[float]:
        """Embed one query and return a defensive copy of its cached vector."""
        if not isinstance(text, str):
            raise EmbeddingServiceError("Embedding input must be a string")
        with self._query_cache_lock:
            cached_embedding = self._query_cache.get(text)
            if cached_embedding is not None:
                self._query_cache.move_to_end(text)
                return list(cached_embedding)

        embedding = tuple(self.encode([text])[0])
        with self._query_cache_lock:
            self._query_cache[text] = embedding
            self._query_cache.move_to_end(text)
            if len(self._query_cache) > 512:
                self._query_cache.popitem(last=False)
        return list(embedding)

    def get_dimension(self) -> int:
        """Return the configured embedding vector dimension."""
        return self._dimension

    def _encode_batch(self, texts: list[str]) -> list[list[float]]:
        payload = {
            "model": self._model_name,
            "input": texts,
            "encoding_format": "float",
            "dimensions": self._dimension,
        }
        response = self._post_embeddings(payload)
        return self._parse_embeddings(response, len(texts))

    def _post_embeddings(self, payload: dict[str, Any]) -> dict[str, Any]:
        last_error: Exception | None = None
        for attempt in range(self._max_retries + 1):
            try:
                response = self._client.post("/embeddings", json=payload)
                if response.status_code in self._RETRYABLE_STATUS_CODES:
                    last_error = EmbeddingServiceError(
                        f"Embedding provider returned retryable status {response.status_code}"
                    )
                else:
                    response.raise_for_status()
                    data = response.json()
                    if not isinstance(data, dict):
                        raise EmbeddingServiceError("Embedding provider returned an invalid response")
                    return data
            except httpx.HTTPStatusError as error:
                raise EmbeddingServiceError(
                    f"Embedding provider returned status {error.response.status_code}"
                ) from error
            except (httpx.HTTPError, ValueError) as error:
                last_error = EmbeddingServiceError("Embedding provider request failed")

            if attempt < self._max_retries:
                time.sleep(0.25 * (2**attempt))

        raise EmbeddingServiceError("Embedding provider request failed after retries") from last_error

    def _parse_embeddings(
        self, response: dict[str, Any], expected_count: int
    ) -> list[list[float]]:
        data = response.get("data")
        if not isinstance(data, list) or len(data) != expected_count:
            raise EmbeddingServiceError("Embedding provider returned an unexpected result count")

        ordered_embeddings: list[list[float] | None] = [None] * expected_count
        for item in data:
            if not isinstance(item, dict):
                raise EmbeddingServiceError("Embedding provider returned an invalid embedding item")
            index = item.get("index")
            vector = item.get("embedding")
            if not isinstance(index, int) or isinstance(index, bool) or not 0 <= index < expected_count:
                raise EmbeddingServiceError("Embedding provider returned an invalid embedding index")
            if ordered_embeddings[index] is not None:
                raise EmbeddingServiceError("Embedding provider returned duplicate embedding indexes")
            if (
                not isinstance(vector, list)
                or len(vector) != self._dimension
                or any(not isinstance(value, (int, float)) or isinstance(value, bool) for value in vector)
            ):
                raise EmbeddingServiceError("Embedding provider returned an invalid embedding vector")
            ordered_embeddings[index] = [float(value) for value in vector]

        if any(vector is None for vector in ordered_embeddings):
            raise EmbeddingServiceError("Embedding provider omitted an embedding result")
        return [vector for vector in ordered_embeddings if vector is not None]


def create_embedding_service(
    model_name: str | None = None, *, settings: Settings | None = None
) -> EmbeddingService:
    """Create an embedding service from settings.

    ``model_name`` is an optional compatibility override for existing CLI/API
    callers. New callers should pass ``settings=...`` or rely on environment
    settings.
    """
    resolved_settings = settings or get_settings()
    selected_api_key = resolved_settings.selected_embedding_api_key
    return EmbeddingService(
        provider=resolved_settings.embedding_provider,
        api_key=selected_api_key.get_secret_value() if selected_api_key else "",
        model_name=model_name or resolved_settings.embedding_model_name,
        dimension=resolved_settings.embedding_dimension,
        batch_size=resolved_settings.embedding_batch_size,
        timeout_seconds=resolved_settings.embedding_timeout_seconds,
        max_retries=resolved_settings.embedding_max_retries,
        base_url=resolved_settings.embedding_base_url,
    )
