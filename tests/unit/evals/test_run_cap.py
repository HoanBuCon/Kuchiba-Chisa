"""`python -m evals run` is refused or estimated before anything is sent (COST-002, S2-005)."""

from pathlib import Path

import httpx
import pytest

from evals.__main__ import main


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[httpx.Request]:
    requests: list[httpx.Request] = []

    async def record(_: httpx.AsyncClient, request: httpx.Request, **__: object) -> None:
        requests.append(request)
        raise httpx.ConnectError("offline", request=request)

    monkeypatch.setattr(httpx.AsyncClient, "send", record)
    return requests


@pytest.mark.parametrize(
    ("flags", "exit_code"),
    [(["--limit", "300"], 3), (["--limit", "1", "--estimate-only"], 0)],
)
def test_run_sends_nothing_over_the_cap_or_when_only_estimating(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    sent: list[httpx.Request],
    flags: list[str],
    exit_code: int,
) -> None:
    argv = ["run", "--base-url", "http://test", "--output", str(tmp_path), *flags]

    assert main(argv) == exit_code
    assert "worst case" in capsys.readouterr().out
    assert sent == []
    assert list(tmp_path.iterdir()) == []
