"""REL-005 / RAG-05: primary reranker, lazy local fallback, dead-key cooldown."""

from __future__ import annotations

from collections.abc import Sequence

import httpx
import pytest

from app.config.settings import Settings
from app.domain.interfaces.observability import CounterSignal, TelemetryDimensions
from app.domain.interfaces.reranker import (
    RerankerDataBoundary,
    RerankerFailureKind,
    RerankerUnavailableError,
)
from app.infrastructure.inference.client import InferenceCrossEncoderReranker
from app.infrastructure.rag.api_cross_encoder_reranker import ApiCrossEncoderReranker
from app.infrastructure.rag.fallback_cross_encoder_reranker import (
    PRIMARY_COOLDOWN_SECONDS,
    FallbackCrossEncoderReranker,
)
from app.infrastructure.rag.reranker_factory import build_cross_encoder_reranker


class _Fake:
    data_boundary = RerankerDataBoundary.REMOTE
    provider_name = "jina"

    def __init__(
        self, scores: list[float] | None = None, *, kind: RerankerFailureKind | None = None
    ) -> None:
        self._scores = scores
        self._kind = kind
        self.calls = 0

    async def rerank(self, query: str, documents: Sequence[str]) -> list[float]:
        self.calls += 1
        if self._kind is not None:
            raise RerankerUnavailableError("down", failure_kind=self._kind)
        return list(self._scores or [])


class _Telemetry:
    def __init__(self) -> None:
        self.served: list[str] = []

    def count(self, signal: CounterSignal, dimensions: TelemetryDimensions, value: int = 1) -> None:
        if signal is CounterSignal.RERANKER_SERVED:
            self.served.append(str(dimensions.outcome))


class _Clock:
    now = 1000.0

    def __call__(self) -> float:
        return self.now


def _build(primary, fallback, *, clock=None, telemetry=None):
    builds: list[int] = []

    def factory():
        builds.append(1)
        return fallback

    reranker = FallbackCrossEncoderReranker(
        primary=primary,
        fallback_factory=factory,
        telemetry=telemetry,
        clock=clock or _Clock(),
    )
    return reranker, builds


@pytest.mark.asyncio
async def test_primary_success_never_builds_the_fallback() -> None:
    telemetry = _Telemetry()
    reranker, builds = _build(_Fake([0.9, 0.1]), _Fake([0.5, 0.5]), telemetry=telemetry)

    assert await reranker.rerank("q", ["a", "b"]) == [0.9, 0.1]
    assert builds == []
    assert telemetry.served == ["primary"]


@pytest.mark.asyncio
async def test_billing_failure_uses_the_fallback() -> None:
    telemetry = _Telemetry()
    fallback = _Fake([0.2, 0.8])
    reranker, builds = _build(
        _Fake(kind=RerankerFailureKind.BILLING), fallback, telemetry=telemetry
    )

    assert await reranker.rerank("q", ["a", "b"]) == [0.2, 0.8]
    assert builds == [1]
    assert telemetry.served == ["fallback"]


@pytest.mark.asyncio
async def test_both_failing_raises_so_the_caller_keeps_fused_order() -> None:
    telemetry = _Telemetry()
    reranker, _ = _build(
        _Fake(kind=RerankerFailureKind.TIMEOUT),
        _Fake(kind=RerankerFailureKind.UNAVAILABLE),
        telemetry=telemetry,
    )

    with pytest.raises(RerankerUnavailableError) as raised:
        await reranker.rerank("q", ["a"])
    assert raised.value.failure_kind is RerankerFailureKind.TIMEOUT
    assert telemetry.served == ["fused"]


@pytest.mark.asyncio
async def test_unavailable_fallback_model_keeps_fused_order() -> None:
    reranker, _ = _build(_Fake(kind=RerankerFailureKind.PROVIDER), None)

    with pytest.raises(RerankerUnavailableError):
        await reranker.rerank("q", ["a"])


@pytest.mark.asyncio
async def test_cooldown_skips_a_dead_primary_then_retries_after_expiry() -> None:
    clock = _Clock()
    primary = _Fake(kind=RerankerFailureKind.AUTH)
    reranker, builds = _build(primary, _Fake([0.4]), clock=clock)

    await reranker.rerank("q", ["a"])
    await reranker.rerank("q", ["a"])
    assert primary.calls == 1
    assert builds == [1]

    clock.now += PRIMARY_COOLDOWN_SECONDS + 1
    await reranker.rerank("q", ["a"])
    assert primary.calls == 2


@pytest.mark.asyncio
async def test_transient_failure_does_not_start_a_cooldown() -> None:
    primary = _Fake(kind=RerankerFailureKind.TIMEOUT)
    reranker, _ = _build(primary, _Fake([0.4]))

    await reranker.rerank("q", ["a"])
    await reranker.rerank("q", ["a"])
    assert primary.calls == 2


def _settings(**overrides: str) -> Settings:
    values = {
        "SECRET_KEY": "a" * 32,
        "DATABASE_URL": "postgresql+asyncpg://chisa:secret@postgres/chisa_db",
        "JWT_SECRET": "b" * 32,
        "DISCORD_WORKLOAD_JWT_SECRET": "c" * 32,
        "RERANKER_PROVIDER": "jina",
        "JINA_API_KEY": "test-key",
    }
    values.update(overrides)
    return Settings(_env_file=None, **values)


@pytest.mark.asyncio
async def test_default_config_keeps_the_plain_primary() -> None:
    async with httpx.AsyncClient() as client:
        reranker = build_cross_encoder_reranker(
            config=_settings(), http_client=client, inference_client=client
        )
    assert isinstance(reranker, ApiCrossEncoderReranker)


@pytest.mark.asyncio
async def test_fallback_setting_wraps_the_primary_and_builds_local_lazily() -> None:
    async with httpx.AsyncClient() as client:
        reranker = build_cross_encoder_reranker(
            config=_settings(
                RERANKER_FALLBACK="local", RERANKER_MODEL="Xenova/ms-marco-MiniLM-L-12-v2"
            ),
            http_client=client,
            inference_client=client,
        )
        assert isinstance(reranker, FallbackCrossEncoderReranker)
        assert reranker.provider_name == "jina"
        assert reranker._fallback is None
        assert isinstance(reranker._get_fallback(), InferenceCrossEncoderReranker)


@pytest.mark.asyncio
async def test_fallback_without_local_model_is_unavailable() -> None:
    async with httpx.AsyncClient() as client:
        reranker = build_cross_encoder_reranker(
            config=_settings(RERANKER_FALLBACK="local"),
            http_client=client,
            inference_client=client,
        )
        assert isinstance(reranker, FallbackCrossEncoderReranker)
        assert reranker._get_fallback() is None
