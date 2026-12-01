"""Fail an eval run fast when the remote reranker has no balance left (REL-005)."""

from __future__ import annotations

import httpx

from app.config.settings import Settings
from app.domain.interfaces.reranker import RerankerFailureKind, RerankerUnavailableError
from app.infrastructure.rag.reranker_factory import build_cross_encoder_reranker

_PROBE_QUERY = "ping"
_PROBE_DOCUMENTS = ("alpha", "beta")
_REMOTE_PROVIDERS = frozenset({"voyage", "jina", "cohere"})


class RerankerBillingError(RuntimeError):
    """The configured remote reranker rejected the call for an exhausted balance."""


async def preflight_reranker(config: Settings, http_client: httpx.AsyncClient) -> None:
    """Score two tiny documents once; raise only when the provider reports billing."""
    if config.RERANKER_PROVIDER not in _REMOTE_PROVIDERS:
        return
    reranker = build_cross_encoder_reranker(
        config=config, http_client=http_client, inference_client=http_client
    )
    if reranker is None:
        return
    try:
        await reranker.rerank(_PROBE_QUERY, _PROBE_DOCUMENTS)
    except RerankerUnavailableError as error:
        # Other failures surface as degraded flags in the run; only billing is silent and sticky.
        if error.failure_kind is RerankerFailureKind.BILLING:
            raise RerankerBillingError(
                f"{reranker.provider_name} reranker balance exhausted: top up before the run, "
                "otherwise results fall back to fusion order"
            ) from error
