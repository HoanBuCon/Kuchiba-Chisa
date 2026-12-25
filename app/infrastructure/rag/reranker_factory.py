"""Composition helper for the approved RAG-05 reranker implementations."""

from __future__ import annotations

import httpx

from app.config.settings import Settings
from app.domain.interfaces.reranker import ICrossEncoderReranker
from app.infrastructure.inference.client import InferenceCrossEncoderReranker
from app.infrastructure.observability import operational_telemetry
from app.infrastructure.rag.api_cross_encoder_reranker import (
    ApiCrossEncoderReranker,
    ApiRerankerProvider,
)
from app.infrastructure.rag.fallback_cross_encoder_reranker import (
    FallbackCrossEncoderReranker,
)


def build_cross_encoder_reranker(
    *,
    config: Settings,
    http_client: httpx.AsyncClient,
    inference_client: httpx.AsyncClient,
) -> ICrossEncoderReranker | None:
    """Construct only an explicitly configured remote or provisioned local adapter."""
    primary = _build_primary(config, http_client, inference_client)
    if primary is None or config.RERANKER_FALLBACK != "local":
        return primary
    if config.RERANKER_PROVIDER == "local":
        return primary
    return FallbackCrossEncoderReranker(
        primary=primary,
        fallback_factory=lambda: _build_local(config, inference_client),
        telemetry=operational_telemetry,
    )


def _build_local(
    config: Settings, inference_client: httpx.AsyncClient
) -> ICrossEncoderReranker | None:
    if not config.RERANKER_MODEL:
        return None
    # The model itself is loaded lazily by the inference service (KNW-007).
    return InferenceCrossEncoderReranker(
        inference_client, timeout_seconds=config.RERANKER_TIMEOUT_SECONDS
    )


def _build_primary(
    config: Settings,
    http_client: httpx.AsyncClient,
    inference_client: httpx.AsyncClient,
) -> ICrossEncoderReranker | None:
    if config.RERANKER_PROVIDER == "disabled":
        return None
    if config.RERANKER_PROVIDER == "local":
        return _build_local(config, inference_client)

    api_key_by_provider = {
        "voyage": config.VOYAGE_API_KEY,
        "jina": config.JINA_API_KEY,
        "cohere": config.COHERE_API_KEY,
    }
    api_key = api_key_by_provider[config.RERANKER_PROVIDER]
    if not api_key:
        return None
    return ApiCrossEncoderReranker(
        provider=ApiRerankerProvider(config.RERANKER_PROVIDER),
        api_key=api_key,
        model_name=config.RERANKER_API_MODEL,
        timeout_seconds=config.RERANKER_TIMEOUT_SECONDS,
        max_documents=config.RERANKER_API_MAX_DOCUMENTS,
        http_client=http_client,
        telemetry=operational_telemetry,
    )
