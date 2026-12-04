"""HTTP adapters for approved remote cross-encoder reranker providers."""

from __future__ import annotations

import asyncio
import logging
import math
import time
from collections.abc import Mapping, Sequence
from enum import StrEnum
from typing import Any

import httpx

from app.domain.interfaces.observability import (
    HistogramSignal,
    IOperationalTelemetry,
    NoopOperationalTelemetry,
    TelemetryDimensions,
    TraceOperation,
)
from app.domain.interfaces.reranker import (
    RerankerDataBoundary,
    RerankerFailureKind,
    RerankerUnavailableError,
)
from app.domain.services.guardrails.pii_redaction import PiiRedactor

logger = logging.getLogger(__name__)

_RATE_LIMIT_STATUS = 429
_PAYMENT_REQUIRED_STATUS = 402
_FORBIDDEN_STATUS = 403
_AUTH_STATUSES = frozenset({401, 403})
# Jina answers 403 (not 402) with this code once the prepaid balance is spent.
_BILLING_EXHAUSTED_CODE = "AUTHZ_INSUFFICIENT_BALANCE"
# Longer Retry-After hints are not honoured, so one throttled call cannot eat the deadline.
_MAX_RETRY_AFTER_SECONDS = 1.0


class ApiRerankerProvider(StrEnum):
    """Remote providers approved for the RAG-05 benchmark."""

    VOYAGE = "voyage"
    JINA = "jina"
    COHERE = "cohere"


class ApiCrossEncoderReranker:
    """Bounded remote reranker with strict response cardinality validation.

    The endpoint is selected from a provider allowlist rather than configuration,
    preventing a deployment setting from becoming an arbitrary outbound URL.
    Callers must apply their evidence policy before invoking this adapter.
    """

    data_boundary = RerankerDataBoundary.REMOTE

    _ENDPOINTS: Mapping[ApiRerankerProvider, str] = {
        ApiRerankerProvider.VOYAGE: "https://api.voyageai.com/v1/rerank",
        ApiRerankerProvider.JINA: "https://api.jina.ai/v1/rerank",
        ApiRerankerProvider.COHERE: "https://api.cohere.com/v2/rerank",
    }

    def __init__(
        self,
        *,
        provider: ApiRerankerProvider,
        api_key: str,
        model_name: str,
        timeout_seconds: float,
        max_documents: int,
        http_client: httpx.AsyncClient,
        pii_redactor: PiiRedactor | None = None,
        telemetry: IOperationalTelemetry | None = None,
    ) -> None:
        if not api_key.strip():
            raise ValueError("reranker API key is required")
        if not model_name.strip():
            raise ValueError("reranker model name is required")
        if timeout_seconds <= 0:
            raise ValueError("reranker timeout must be positive")
        if max_documents < 1:
            raise ValueError("reranker max_documents must be positive")
        self._provider = provider
        self._api_key = api_key
        self._model_name = model_name
        self._timeout_seconds = timeout_seconds
        self._max_documents = max_documents
        self._http_client = http_client
        self._pii_redactor = pii_redactor or PiiRedactor()
        self._telemetry = telemetry or NoopOperationalTelemetry()
        self._last_http_latency_ms: float | None = None

    @property
    def last_http_latency_ms(self) -> float | None:
        """Latency of the latest successfully validated provider response."""
        return self._last_http_latency_ms

    @property
    def provider_name(self) -> str:
        return self._provider.value

    async def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        """Return one finite score per document or a typed unavailable result."""
        self._last_http_latency_ms = None
        if not query.strip() or not documents:
            return []
        if len(documents) > self._max_documents:
            raise RerankerUnavailableError("reranker candidate limit exceeded")
        if not all(document.strip() for document in documents):
            raise RerankerUnavailableError("reranker received an empty candidate")

        redacted_query = self._pii_redactor.redact(query).value
        redacted_documents = [
            self._pii_redactor.redact(document).value for document in documents
        ]
        payload: dict[str, Any] = {
            "model": self._model_name,
            "query": redacted_query,
            "documents": redacted_documents,
        }
        if self._provider is ApiRerankerProvider.VOYAGE:
            # Voyage names this field ``top_k``.  Using the Cohere/Jina
            # spelling (``top_n``) makes a valid model request fail with 400.
            payload["top_k"] = len(documents)
        else:
            payload["top_n"] = len(documents)
        if self._provider is ApiRerankerProvider.JINA:
            payload["return_documents"] = False

        request_started = time.perf_counter()
        dimensions = TelemetryDimensions(
            provider=self._provider.value, stage="provider_http"
        )
        try:
            with self._telemetry.span(TraceOperation.RAG_RERANK, dimensions) as span:
                response = await self._post_with_one_rate_limit_retry(
                    payload, request_started
                )
                response.raise_for_status()
                response_payload = response.json()
                scores = self._parse_scores(response_payload, len(documents))
                elapsed_seconds = time.perf_counter() - request_started
                self._last_http_latency_ms = elapsed_seconds * 1000
                self._telemetry.observe(
                    HistogramSignal.RAG_RERANKER_DURATION,
                    elapsed_seconds,
                    dimensions,
                )
                span.set_status("ok")
                return scores
        except httpx.TimeoutException as error:
            raise RerankerUnavailableError(
                "remote reranker timed out",
                failure_kind=RerankerFailureKind.TIMEOUT,
            ) from error
        except httpx.HTTPStatusError as error:
            failure_kind = self._status_failure_kind(error.response)
            raise RerankerUnavailableError(
                "remote reranker is unavailable", failure_kind=failure_kind
            ) from error
        except httpx.RequestError as error:
            raise RerankerUnavailableError(
                "remote reranker is unavailable",
                failure_kind=RerankerFailureKind.PROVIDER,
            ) from error
        except (TypeError, ValueError) as error:
            raise RerankerUnavailableError(
                "remote reranker returned invalid JSON",
                failure_kind=RerankerFailureKind.INVALID_RESPONSE,
            ) from error

        except RerankerUnavailableError as error:
            raise RerankerUnavailableError(
                "remote reranker returned an invalid response",
                failure_kind=RerankerFailureKind.INVALID_RESPONSE,
            ) from error

    def _status_failure_kind(self, response: httpx.Response) -> RerankerFailureKind:
        if response.status_code == _RATE_LIMIT_STATUS:
            return RerankerFailureKind.RATE_LIMIT
        if self._is_billing_exhausted(response):
            # Only the provider code is logged: the body may echo account details.
            logger.warning(
                "reranker_billing_exhausted",
                extra={"provider": self._provider.value, "status": response.status_code},
            )
            return RerankerFailureKind.BILLING
        if response.status_code in _AUTH_STATUSES:
            return RerankerFailureKind.AUTH
        return RerankerFailureKind.PROVIDER

    @staticmethod
    def _is_billing_exhausted(response: httpx.Response) -> bool:
        if response.status_code == _PAYMENT_REQUIRED_STATUS:
            return True
        if response.status_code != _FORBIDDEN_STATUS:
            return False
        try:
            body = response.json()
        except ValueError:
            return False
        return isinstance(body, dict) and body.get("code") == _BILLING_EXHAUSTED_CODE

    async def _post_with_one_rate_limit_retry(
        self, payload: dict[str, Any], request_started: float
    ) -> httpx.Response:
        """POST once; on HTTP 429 wait Retry-After and retry once inside the same deadline."""
        response = await self._post(payload, self._timeout_seconds)
        if response.status_code != _RATE_LIMIT_STATUS:
            return response
        wait_seconds = self._retry_after_seconds(response)
        remaining = self._timeout_seconds - (time.perf_counter() - request_started)
        if wait_seconds is None or remaining - wait_seconds <= 0:
            return response
        await asyncio.sleep(wait_seconds)
        remaining = self._timeout_seconds - (time.perf_counter() - request_started)
        return await self._post(payload, remaining)

    async def _post(self, payload: dict[str, Any], timeout_seconds: float) -> httpx.Response:
        return await self._http_client.post(
            self._ENDPOINTS[self._provider],
            headers={
                "Authorization": f"Bearer {self._api_key}",
                "Content-Type": "application/json",
            },
            json=payload,
            timeout=timeout_seconds,
        )

    @staticmethod
    def _retry_after_seconds(response: httpx.Response) -> float | None:
        """Return the Retry-After wait when within the cap, a short pause when absent."""
        raw = response.headers.get("Retry-After")
        if raw is None:
            return _MAX_RETRY_AFTER_SECONDS / 2
        try:
            seconds = float(raw)
        except ValueError:
            return None
        if not 0 <= seconds <= _MAX_RETRY_AFTER_SECONDS:
            return None
        return seconds

    def _parse_scores(self, response_payload: object, expected_count: int) -> list[float]:
        if not isinstance(response_payload, dict):
            raise RerankerUnavailableError("remote reranker returned an invalid response")
        results_key = "data" if self._provider is ApiRerankerProvider.VOYAGE else "results"
        raw_results = response_payload.get(results_key)
        if not isinstance(raw_results, list) or len(raw_results) != expected_count:
            raise RerankerUnavailableError("remote reranker returned invalid score cardinality")

        scores: list[float | None] = [None] * expected_count
        for result in raw_results:
            if not isinstance(result, dict):
                raise RerankerUnavailableError("remote reranker returned an invalid score")
            index = result.get("index")
            relevance_score = result.get("relevance_score")
            if (
                not isinstance(index, int)
                or isinstance(index, bool)
                or not 0 <= index < expected_count
                or scores[index] is not None
                or not isinstance(relevance_score, int | float)
                or isinstance(relevance_score, bool)
                or not math.isfinite(float(relevance_score))
            ):
                raise RerankerUnavailableError("remote reranker returned an invalid score")
            scores[index] = float(relevance_score)

        if any(score is None for score in scores):
            raise RerankerUnavailableError("remote reranker returned incomplete scores")
        return [score for score in scores if score is not None]
