"""RAG-05 contract tests for remote reranker adapters without provider calls."""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import InMemoryMetricReader
from opentelemetry.sdk.trace import TracerProvider

from app.domain.interfaces.observability import HistogramSignal
from app.domain.interfaces.reranker import (
    RerankerDataBoundary,
    RerankerFailureKind,
    RerankerUnavailableError,
)
from app.infrastructure.observability.otel import OpenTelemetryOperationalTelemetry
from app.infrastructure.rag.api_cross_encoder_reranker import (
    ApiCrossEncoderReranker,
    ApiRerankerProvider,
)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("provider", "response_key", "expected_url"),
    [
        (ApiRerankerProvider.VOYAGE, "data", "https://api.voyageai.com/v1/rerank"),
        (ApiRerankerProvider.JINA, "results", "https://api.jina.ai/v1/rerank"),
        (ApiRerankerProvider.COHERE, "results", "https://api.cohere.com/v2/rerank"),
    ],
)
async def test_remote_adapter_reconstructs_scores_in_input_order(
    provider: ApiRerankerProvider,
    response_key: str,
    expected_url: str,
) -> None:
    received: dict[str, Any] = {}
    metric_reader = InMemoryMetricReader()
    telemetry = OpenTelemetryOperationalTelemetry(
        TracerProvider().get_tracer("reranker-http-test"),
        MeterProvider(metric_readers=(metric_reader,)).get_meter("reranker-http-test"),
    )

    def handler(request: httpx.Request) -> httpx.Response:
        received["url"] = str(request.url)
        received["headers"] = dict(request.headers)
        received["json"] = json.loads(request.content)
        return httpx.Response(
            200,
            json={
                response_key: [
                    {"index": 1, "relevance_score": 0.91},
                    {"index": 0, "relevance_score": 0.14},
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        reranker = ApiCrossEncoderReranker(
            provider=provider,
            api_key="test-key",
            model_name="test-model",
            timeout_seconds=1.0,
            max_documents=15,
            http_client=client,
            telemetry=telemetry,
        )
        scores = await reranker.rerank("query", ["first", "second"])

    assert reranker.data_boundary is RerankerDataBoundary.REMOTE
    assert reranker.last_http_latency_ms is not None
    assert reranker.last_http_latency_ms >= 0
    assert scores == [0.14, 0.91]
    assert received["url"] == expected_url
    assert received["headers"]["authorization"] == "Bearer test-key"
    expected_limit_field = "top_k" if provider is ApiRerankerProvider.VOYAGE else "top_n"
    unexpected_limit_field = "top_n" if expected_limit_field == "top_k" else "top_k"
    assert received["json"][expected_limit_field] == 2
    assert unexpected_limit_field not in received["json"]
    assert ("return_documents" in received["json"]) is (
        provider is ApiRerankerProvider.JINA
    )
    metric_data = metric_reader.get_metrics_data()
    assert metric_data is not None
    metric_names = {
        metric.name
        for resource in metric_data.resource_metrics
        for scope in resource.scope_metrics
        for metric in scope.metrics
    }
    assert HistogramSignal.RAG_RERANKER_DURATION.value in metric_names


@pytest.mark.asyncio
async def test_remote_adapter_rejects_partial_or_duplicate_scores() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "results": [
                    {"index": 0, "relevance_score": 0.91},
                    {"index": 0, "relevance_score": 0.14},
                ]
            },
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        reranker = ApiCrossEncoderReranker(
            provider=ApiRerankerProvider.JINA,
            api_key="test-key",
            model_name="test-model",
            timeout_seconds=1.0,
            max_documents=15,
            http_client=client,
        )
        with pytest.raises(RerankerUnavailableError, match="invalid response") as error:
            await reranker.rerank("query", ["first", "second"])
    assert error.value.failure_kind is RerankerFailureKind.INVALID_RESPONSE
    assert reranker.last_http_latency_ms is None


@pytest.mark.asyncio
async def test_remote_adapter_converts_rate_limit_to_typed_unavailability() -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"message": "rate limited"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        reranker = ApiCrossEncoderReranker(
            provider=ApiRerankerProvider.COHERE,
            api_key="test-key",
            model_name="test-model",
            timeout_seconds=1.0,
            max_documents=15,
            http_client=client,
        )
        with pytest.raises(RerankerUnavailableError, match="unavailable") as error:
            await reranker.rerank("query", ["first"])
    assert error.value.failure_kind is RerankerFailureKind.RATE_LIMIT


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("status", "body", "expected_kind"),
    [
        (
            403,
            {"detail": "Insufficient account balance", "code": "AUTHZ_INSUFFICIENT_BALANCE"},
            RerankerFailureKind.BILLING,
        ),
        (402, {"detail": "Payment required"}, RerankerFailureKind.BILLING),
        (403, {"detail": "Forbidden", "code": "AUTHZ_OTHER"}, RerankerFailureKind.PROVIDER),
        (403, "not json", RerankerFailureKind.PROVIDER),
        (403, ["AUTHZ_INSUFFICIENT_BALANCE"], RerankerFailureKind.PROVIDER),
        (500, {"code": "AUTHZ_INSUFFICIENT_BALANCE"}, RerankerFailureKind.PROVIDER),
    ],
)
async def test_remote_adapter_classifies_exhausted_balance_as_billing(
    status: int, body: object, expected_kind: RerankerFailureKind
) -> None:
    def handler(_: httpx.Request) -> httpx.Response:
        if isinstance(body, str):
            return httpx.Response(status, text=body)
        return httpx.Response(status, json=body)

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        reranker = ApiCrossEncoderReranker(
            provider=ApiRerankerProvider.JINA,
            api_key="test-key",
            model_name="test-model",
            timeout_seconds=1.0,
            max_documents=15,
            http_client=client,
        )
        with pytest.raises(RerankerUnavailableError) as error:
            await reranker.rerank("query", ["first"])
    assert error.value.failure_kind is expected_kind


@pytest.mark.asyncio
async def test_remote_adapter_rejects_candidate_count_over_the_configured_budget() -> None:
    def no_request(_: httpx.Request) -> httpx.Response:
        raise AssertionError("the provider must not be called")

    async with httpx.AsyncClient(transport=httpx.MockTransport(no_request)) as client:
        reranker = ApiCrossEncoderReranker(
            provider=ApiRerankerProvider.VOYAGE,
            api_key="test-key",
            model_name="test-model",
            timeout_seconds=1.0,
            max_documents=1,
            http_client=client,
        )
        with pytest.raises(RerankerUnavailableError, match="candidate limit"):
            await reranker.rerank("query", ["first", "second"])


@pytest.mark.asyncio
async def test_remote_adapter_redacts_pii_before_the_provider_boundary() -> None:
    received: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        received.update(json.loads(request.content))
        return httpx.Response(
            200,
            json={"results": [{"index": 0, "relevance_score": 0.8}]},
        )

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        reranker = ApiCrossEncoderReranker(
            provider=ApiRerankerProvider.JINA,
            api_key="test-key",
            model_name="test-model",
            timeout_seconds=1.0,
            max_documents=15,
            http_client=client,
        )
        await reranker.rerank(
            "lore about user@example.com",
            ["Contact user@example.com for private records."],
        )

    assert "user@example.com" not in received["query"]
    assert "user@example.com" not in received["documents"][0]
    assert "[REDACTED_EMAIL]" in received["query"]


def _jina_reranker(client: httpx.AsyncClient, timeout: float = 5.0) -> ApiCrossEncoderReranker:
    return ApiCrossEncoderReranker(
        provider=ApiRerankerProvider.JINA,
        api_key="test-key",
        model_name="test-model",
        timeout_seconds=timeout,
        max_documents=15,
        http_client=client,
    )


@pytest.mark.asyncio
async def test_rate_limited_call_is_retried_once_after_retry_after() -> None:
    calls: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"Retry-After": "0"})
        return httpx.Response(200, json={"results": [{"index": 0, "relevance_score": 0.7}]})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        scores = await _jina_reranker(client).rerank("query", ["only"])

    assert scores == [0.7]
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_persistent_rate_limit_stops_after_one_retry_as_rate_limit_failure() -> None:
    calls: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, headers={"Retry-After": "0"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RerankerUnavailableError) as error:
            await _jina_reranker(client).rerank("query", ["only"])

    assert error.value.failure_kind is RerankerFailureKind.RATE_LIMIT
    assert len(calls) == 2


@pytest.mark.asyncio
async def test_rate_limit_is_not_retried_when_retry_after_exceeds_the_cap() -> None:
    calls: list[int] = []

    def handler(_: httpx.Request) -> httpx.Response:
        calls.append(1)
        return httpx.Response(429, headers={"Retry-After": "30"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        with pytest.raises(RerankerUnavailableError) as error:
            await _jina_reranker(client).rerank("query", ["only"])

    assert error.value.failure_kind is RerankerFailureKind.RATE_LIMIT
    assert len(calls) == 1
