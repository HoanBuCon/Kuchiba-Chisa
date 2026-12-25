"""Cloudflare ranges refresh command: rendering, validation, shrink guard, check mode."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from scripts import refresh_cloudflare_ips as refresh

ROOT = Path(__file__).resolve().parents[3]
TODAY = date(2026, 12, 9)
V4 = ["173.245.48.0/20", "103.21.244.0/22", "103.22.200.0/22", "103.31.4.0/22"]
V6 = ["2400:cb00::/32", "2606:4700::/32"]
ADDED = [*V4, "198.51.100.0/24"]


def _fetcher(v4: list[str], v6: list[str]):
    pages = {refresh.IPS_V4_URL: "\n".join(v4) + "\n", refresh.IPS_V6_URL: "\n".join(v6) + "\n"}
    return pages.__getitem__


def _snippet(tmp_path: Path, v4=V4, v6=V6) -> Path:
    path = tmp_path / "cloudflare_ips.caddy"
    text = refresh.render_snippet([*v4, *v6], date(2026, 1, 1))
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def test_render_keeps_caddy_format_and_extra_peer() -> None:
    text = refresh.render_snippet([*V4, *V6], TODAY)

    assert "fetched on 2026-12-09" in text
    assert "trusted_proxies static \\\n\t173.245.48.0/20 \\\n" in text
    assert text.endswith("\t2606:4700::/32 \\\n\t172.28.0.20/32\n")
    assert refresh.read_current_ranges(text) == [*V4, *V6]


def test_committed_snippet_round_trips_through_the_renderer() -> None:
    committed = (ROOT / refresh.SNIPPET_PATH).read_text(encoding="utf-8")
    ranges = refresh.read_current_ranges(committed)

    rendered = refresh.render_snippet(ranges, TODAY)

    assert refresh.read_current_ranges(rendered) == ranges
    assert ranges and all(entry not in refresh.EXTRA_PEERS for entry in ranges)


@pytest.mark.parametrize("bad", ["not-an-ip", "10.0.0.1/8", "300.1.1.0/24"])
def test_invalid_entry_is_refused(bad: str) -> None:
    with pytest.raises(refresh.RangesRefusedError, match="invalid network"):
        refresh.parse_ranges(f"{V4[0]}\n{bad}\n", "src")


def test_empty_list_is_refused() -> None:
    with pytest.raises(refresh.RangesRefusedError, match="empty"):
        refresh.parse_ranges("\n \n", "src")


def test_duplicates_are_dropped() -> None:
    assert refresh.parse_ranges(f"{V4[0]}\n{V4[0]}\n", "src") == [V4[0]]


def test_shrink_beyond_half_is_refused() -> None:
    with pytest.raises(refresh.RangesRefusedError, match="IPv4 list shrank from 4 to 1"):
        refresh.ensure_not_shrunk([*V4, *V6], V4[:1], V6)


def test_shrink_of_exactly_half_is_allowed() -> None:
    refresh.ensure_not_shrunk([*V4, *V6], V4[:2], V6[:1])


def test_run_writes_new_ranges(tmp_path: Path) -> None:
    path = _snippet(tmp_path)
    added = ADDED

    code = refresh.run(["--path", str(path)], _fetcher(added, V6), TODAY)

    assert code == refresh.EXIT_OK
    assert refresh.read_current_ranges(path.read_text(encoding="utf-8")) == [*added, *V6]
    assert "fetched on 2026-12-09" in path.read_text(encoding="utf-8")


def test_run_leaves_file_untouched_when_up_to_date(tmp_path: Path) -> None:
    path = _snippet(tmp_path)
    before = path.read_bytes()

    code = refresh.run(["--path", str(path)], _fetcher(V4, V6), TODAY)

    assert code == refresh.EXIT_OK
    assert path.read_bytes() == before


def test_check_mode_flags_outdated_without_writing(tmp_path: Path) -> None:
    path = _snippet(tmp_path)
    before = path.read_bytes()

    code = refresh.run(["--check", "--path", str(path)], _fetcher(ADDED, V6), TODAY)

    assert code == refresh.EXIT_OUTDATED
    assert path.read_bytes() == before


def test_check_mode_passes_when_current(tmp_path: Path) -> None:
    path = _snippet(tmp_path)

    assert refresh.run(["--check", "--path", str(path)], _fetcher(V4, V6), TODAY) == refresh.EXIT_OK


def test_dry_run_prints_diff_without_writing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _snippet(tmp_path)
    before = path.read_bytes()

    code = refresh.run(["--dry-run", "--path", str(path)], _fetcher(ADDED, V6), TODAY)

    assert code == refresh.EXIT_OK
    assert "+\t198.51.100.0/24" in capsys.readouterr().out
    assert path.read_bytes() == before


def test_run_refuses_and_keeps_file_on_bad_data(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _snippet(tmp_path)
    before = path.read_bytes()

    code = refresh.run(["--path", str(path)], _fetcher(V4, []), TODAY)

    assert code == refresh.EXIT_REFUSED
    assert "refused" in capsys.readouterr().err
    assert path.read_bytes() == before


def test_run_reports_network_failure_as_refusal(tmp_path: Path) -> None:
    path = _snippet(tmp_path)

    def broken(_url: str) -> str:
        raise OSError("offline")

    assert refresh.run(["--path", str(path)], broken, TODAY) == refresh.EXIT_REFUSED


def test_fetch_refuses_plain_http() -> None:
    with pytest.raises(refresh.RangesRefusedError, match="non-HTTPS"):
        refresh.fetch_text("http://www.cloudflare.com/ips-v4")
