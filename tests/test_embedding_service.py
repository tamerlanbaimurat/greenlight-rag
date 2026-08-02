"""Tests for the hosted embedding service without network access."""

import json

import httpx
import pytest

from src.embedding_service import EmbeddingService, EmbeddingServiceError


def make_service(handler, *, dimension=3, batch_size=2, retries=0):
    transport = httpx.MockTransport(handler)
    client = httpx.Client(transport=transport, base_url="https://embeddings.test")
    return EmbeddingService(
        provider="openai",
        api_key="test-key",
        model_name="test-model",
        dimension=dimension,
        batch_size=batch_size,
        timeout_seconds=1,
        max_retries=retries,
        client=client,
    )


def test_encode_batches_and_restores_provider_response_order():
    calls = []

    def handler(request):
        payload = json.loads(request.content)
        calls.append(payload)
        values = payload["input"]
        data = [
            {"index": index, "embedding": [float(index), float(index + 1), 1.0]}
            for index in reversed(range(len(values)))
        ]
        return httpx.Response(200, json={"data": data})

    service = make_service(handler)

    assert service.encode(["one", "two", "three"]) == [
        [0.0, 1.0, 1.0],
        [1.0, 2.0, 1.0],
        [0.0, 1.0, 1.0],
    ]
    assert [call["input"] for call in calls] == [["one", "two"], ["three"]]
    assert all(call["dimensions"] == 3 for call in calls)


def test_encode_single_is_cached_and_returns_a_defensive_copy():
    call_count = 0

    def handler(request):
        nonlocal call_count
        call_count += 1
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1, 2, 3]}]})

    service = make_service(handler)
    first = service.encode_single("same query")
    first[0] = 99

    assert service.encode_single("same query") == [1.0, 2.0, 3.0]
    assert call_count == 1


@pytest.mark.parametrize(
    "response",
    [
        {"data": [{"index": 0, "embedding": [1, 2]}]},
        {"data": [{"index": 0, "embedding": [1, 2, 3]}, {"index": 0, "embedding": [1, 2, 3]}]},
        {"data": [{"index": 1, "embedding": [1, 2, 3]}]},
    ],
)
def test_encode_rejects_invalid_provider_responses(response):
    service = make_service(lambda request: httpx.Response(200, json=response))

    with pytest.raises(EmbeddingServiceError):
        service.encode(["one"])


def test_retryable_response_is_retried(monkeypatch):
    call_count = 0

    def handler(request):
        nonlocal call_count
        call_count += 1
        if call_count == 1:
            return httpx.Response(429, json={})
        return httpx.Response(200, json={"data": [{"index": 0, "embedding": [1, 2, 3]}]})

    monkeypatch.setattr("src.embedding_service.time.sleep", lambda _: None)
    service = make_service(handler, retries=1)

    assert service.encode(["one"]) == [[1.0, 2.0, 3.0]]
    assert call_count == 2
