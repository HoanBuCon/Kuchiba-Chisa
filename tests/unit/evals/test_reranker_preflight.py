"""The eval guard stops on an exhausted reranker balance without any real provider call."""

import httpx
import pytest

from app.config.settings import Settings
from evals.__main__ import EXIT_RERANKER_BILLING, main
from evals.reranker_preflight import RerankerBillingError, preflight_reranker

BILLING_BODY = {"detail": "Insufficient account balance", "code": "AUTHZ_INSUFFICIENT_BALANCE"}


def _settings(provider: str) -> Settings:
    return Settings(
        _env_file=None,
        RERANKER_PROVIDER=provider,
        JINA_API_KEY="test-key",
    )


def _client(status: int, body: dict, calls: list[dict]) -> httpx.AsyncClient:
    def handler(request: httpx.Request) -> httpx.Response:
        calls.append({"url": str(request.url), "body": request.content})
        return httpx.Response(status, json=body)

    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


@pytest.mark.asyncio
async def test_preflight_raises_on_billing_with_a_tiny_two_document_call() -> None:
    calls: list[dict] = []
    async with _client(403, BILLING_BODY, calls) as client:
        with pytest.raises(RerankerBillingError, match="jina"):
            await preflight_reranker(_settings("jina"), client)
    assert len(calls) == 1
    assert calls[0]["body"].count(b'"') < 200


@pytest.mark.asyncio
async def test_preflight_passes_when_the_provider_scores_the_documents() -> None:
    calls: list[dict] = []
    ok = {"results": [{"index": 0, "relevance_score": 0.9}, {"index": 1, "relevance_score": 0.1}]}
    async with _client(200, ok, calls) as client:
        await preflight_reranker(_settings("jina"), client)
    assert len(calls) == 1


@pytest.mark.asyncio
async def test_preflight_ignores_non_billing_failures() -> None:
    calls: list[dict] = []
    async with _client(500, {"detail": "boom"}, calls) as client:
        await preflight_reranker(_settings("jina"), client)


@pytest.mark.asyncio
@pytest.mark.parametrize("provider", ["disabled", "local"])
async def test_preflight_skips_a_disabled_or_local_reranker(provider: str) -> None:
    calls: list[dict] = []
    async with _client(403, BILLING_BODY, calls) as client:
        await preflight_reranker(_settings(provider), client)
    assert calls == []


def test_run_command_exits_non_zero_before_any_case_when_billing_is_exhausted(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    async def exhausted(*_: object) -> None:
        raise RerankerBillingError("jina reranker balance exhausted")

    def must_not_run(*_: object) -> None:
        raise AssertionError("no case may run after a billing failure")

    monkeypatch.setattr("evals.reranker_preflight.preflight_reranker", exhausted)
    monkeypatch.setattr("evals.__main__.run_golden_set", must_not_run)

    argv = ["run", "--base-url", "http://test", "--max-usd", "10"]

    assert main(argv) == EXIT_RERANKER_BILLING
    assert "balance exhausted" in capsys.readouterr().err
