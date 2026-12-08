"""Refresh deploy/caddy/cloudflare_ips.caddy from Cloudflare's official IP lists.

Primary source: https://www.cloudflare.com/ips-v4 and /ips-v6 (plain text, one CIDR per line).
Nothing here runs at deploy or request time: it is a manual maintenance command.
"""

from __future__ import annotations

import argparse
import difflib
import ipaddress
import re
import sys
import urllib.request
from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime
from pathlib import Path

SNIPPET_PATH = Path("deploy/caddy/cloudflare_ips.caddy")
IPS_V4_URL = "https://www.cloudflare.com/ips-v4"
IPS_V6_URL = "https://www.cloudflare.com/ips-v6"
FETCH_TIMEOUT_SECONDS = 15

# Peers trusted besides Cloudflare: the `cloudflared` container of tunnel mode (docker-compose.yml).
EXTRA_PEERS = ("172.28.0.20/32",)

# A list that loses more than this fraction of its entries is more likely an outage than a change.
MAX_SHRINK_FRACTION = 0.5

EXIT_OK = 0
EXIT_OUTDATED = 1
EXIT_REFUSED = 2

Fetcher = Callable[[str], str]

_ENTRY_PATTERN = re.compile(r"^\t(\S+?)(?: \\)?$")
_HEADER = """\
# Peers allowed to tell Caddy the real client address (CF-Connecting-IP, X-Forwarded-For).
# Anyone else connecting directly cannot spoof those headers: Caddy ignores them.
#
# Cloudflare edge ranges from https://www.cloudflare.com/ips-v4 and /ips-v6, fetched on {fetched}.
# Refresh with `make cloudflare-ips` (check only: `make cloudflare-ips-check`) when Cloudflare
# announces a change, then redeploy the `web` service. Nothing is downloaded at runtime.
# 172.28.0.20/32 is the `cloudflared` container of tunnel mode (docker-compose.yml).
"""


class RangesRefusedError(Exception):
    """The fetched ranges must not replace the committed ones."""


def parse_ranges(text: str, source: str) -> list[str]:
    """Validate one CIDR per line and return them in published order, without duplicates."""
    ranges: list[str] = []
    for number, raw in enumerate(text.splitlines(), start=1):
        line = raw.strip()
        if not line:
            continue
        try:
            network = ipaddress.ip_network(line, strict=True)
        except ValueError as error:
            message = f"{source} line {number}: invalid network {line!r} ({error})"
            raise RangesRefusedError(message) from error
        if str(network) not in ranges:
            ranges.append(str(network))
    if not ranges:
        raise RangesRefusedError(f"{source}: the list is empty")
    return ranges


def read_current_ranges(snippet: str) -> list[str]:
    """Extract the Cloudflare entries of an existing snippet, leaving the extra peers out."""
    entries = []
    for line in snippet.splitlines():
        match = _ENTRY_PATTERN.match(line)
        if match and match.group(1) not in EXTRA_PEERS:
            entries.append(match.group(1))
    return entries


def _count_by_family(ranges: Sequence[str]) -> tuple[int, int]:
    v6 = sum(":" in item for item in ranges)
    return len(ranges) - v6, v6


def ensure_not_shrunk(current: Sequence[str], new_v4: Sequence[str], new_v6: Sequence[str]) -> None:
    """Refuse a replacement that drops more than half of either address family."""
    for family, before, after in zip(
        ("IPv4", "IPv6"), _count_by_family(current), (len(new_v4), len(new_v6)), strict=True
    ):
        if before and after < before * (1 - MAX_SHRINK_FRACTION):
            message = f"{family} list shrank from {before} to {after} entries; refusing"
            raise RangesRefusedError(message)


def render_snippet(ranges: Sequence[str], fetched: date) -> str:
    """Render the Caddy snippet; the format is load-bearing for `read_current_ranges`."""
    entries = [*ranges, *EXTRA_PEERS]
    body = "trusted_proxies static \\\n" + " \\\n".join(f"\t{entry}" for entry in entries) + "\n"
    return _HEADER.format(fetched=fetched.isoformat()) + body


def fetch_text(url: str) -> str:
    """Download a small public text file over HTTPS."""
    if not url.startswith("https://"):
        raise RangesRefusedError(f"refusing non-HTTPS source {url}")
    request = urllib.request.Request(url, headers={"User-Agent": "chisa-cloudflare-ips-refresh"})  # noqa: S310
    with urllib.request.urlopen(request, timeout=FETCH_TIMEOUT_SECONDS) as response:  # noqa: S310
        return response.read().decode("utf-8")


def build_snippet(current_text: str, fetch: Fetcher, today: date) -> tuple[str, bool]:
    """Return the snippet to store and whether the ranges differ from the current one."""
    new_v4 = parse_ranges(fetch(IPS_V4_URL), IPS_V4_URL)
    new_v6 = parse_ranges(fetch(IPS_V6_URL), IPS_V6_URL)
    current = read_current_ranges(current_text)
    ensure_not_shrunk(current, new_v4, new_v6)
    if set(current) == {*new_v4, *new_v6}:
        return current_text, False
    return render_snippet([*new_v4, *new_v6], today), True


def _diff(before: str, after: str, path: Path) -> str:
    lines = difflib.unified_diff(
        before.splitlines(), after.splitlines(), f"a/{path}", f"b/{path}", lineterm=""
    )
    return "\n".join(lines)


def run(argv: Sequence[str], fetch: Fetcher = fetch_text, today: date | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--path", type=Path, default=SNIPPET_PATH, help="snippet to refresh")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="exit 1 if outdated; write nothing")
    mode.add_argument("--dry-run", action="store_true", help="print the diff; write nothing")
    args = parser.parse_args(argv)

    current_text = args.path.read_text(encoding="utf-8")
    try:
        new_text, changed = build_snippet(current_text, fetch, today or datetime.now(UTC).date())
    except (RangesRefusedError, OSError) as error:
        print(f"refused: {error}", file=sys.stderr)
        return EXIT_REFUSED

    if not changed:
        print(f"{args.path} is up to date")
        return EXIT_OK
    if args.check:
        print(f"{args.path} is outdated: run `make cloudflare-ips`", file=sys.stderr)
        return EXIT_OUTDATED
    if args.dry_run:
        print(_diff(current_text, new_text, args.path))
        return EXIT_OK
    args.path.write_text(new_text, encoding="utf-8", newline="\n")
    print(f"{args.path} refreshed; review the diff and redeploy `web`")
    return EXIT_OK


if __name__ == "__main__":
    sys.exit(run(sys.argv[1:]))
