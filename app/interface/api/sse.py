"""Server-Sent Events helpers shared by every streaming endpoint."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress

# An SSE comment line: clients ignore it, but it keeps an idle proxy connection alive.
SSE_HEARTBEAT_FRAME = ": ping\n\n"


async def with_heartbeat(source: AsyncIterator[str], interval_seconds: float) -> AsyncIterator[str]:
    """Yield the source's frames, adding a comment frame whenever it is idle for the interval.

    Cloudflare closes a response that sends no bytes for 100 s, and a turn can think longer.
    """
    pending: asyncio.Future[str] | None = None
    try:
        while True:
            if pending is None:
                pending = asyncio.ensure_future(anext(source))
            done, _ = await asyncio.wait({pending}, timeout=interval_seconds)
            if not done:
                yield SSE_HEARTBEAT_FRAME
                continue
            finished, pending = pending, None
            try:
                frame = finished.result()
            except StopAsyncIteration:
                return
            yield frame
    finally:
        # Also reached when the client disconnects: stop the in-flight read, then the source.
        if pending is not None:
            pending.cancel()
            with suppress(asyncio.CancelledError, Exception):
                await pending
        aclose = getattr(source, "aclose", None)
        if aclose is not None:
            await aclose()
