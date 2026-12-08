"""SSE heartbeat: an idle stream stays alive for Cloudflare, a busy one is untouched."""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator

from app.interface.api.sse import SSE_HEARTBEAT_FRAME, with_heartbeat

INTERVAL = 0.05


async def _collect(stream: AsyncIterator[str]) -> list[str]:
    return [frame async for frame in stream]


async def test_idle_source_gets_comment_frames_between_events() -> None:
    async def slow() -> AsyncIterator[str]:
        yield "first"
        await asyncio.sleep(INTERVAL * 3.5)
        yield "second"

    frames = await _collect(with_heartbeat(slow(), INTERVAL))
    assert frames[0] == "first" and frames[-1] == "second"
    assert frames.count(SSE_HEARTBEAT_FRAME) >= 2
    assert SSE_HEARTBEAT_FRAME.startswith(":") and SSE_HEARTBEAT_FRAME.endswith("\n\n")


async def test_flowing_events_get_no_heartbeat() -> None:
    async def fast() -> AsyncIterator[str]:
        for index in range(5):
            yield f"event-{index}"

    frames = await _collect(with_heartbeat(fast(), 10.0))
    assert frames == [f"event-{index}" for index in range(5)]


async def test_source_error_propagates_to_the_consumer() -> None:
    async def broken() -> AsyncIterator[str]:
        yield "ok"
        raise RuntimeError("boom")

    received: list[str] = []
    try:
        async for frame in with_heartbeat(broken(), 10.0):
            received.append(frame)
    except RuntimeError as error:
        assert str(error) == "boom"
    else:
        raise AssertionError("the source error was swallowed")
    assert received == ["ok"]


async def test_cancelling_the_consumer_closes_the_source_without_leaking_tasks() -> None:
    closed = asyncio.Event()

    async def endless() -> AsyncIterator[str]:
        try:
            while True:
                await asyncio.sleep(3600)
                yield "never"
        finally:
            closed.set()

    async def consume() -> None:
        async for _ in with_heartbeat(endless(), INTERVAL):
            pass

    before = asyncio.all_tasks()
    consumer = asyncio.create_task(consume())
    await asyncio.sleep(INTERVAL * 2.5)
    consumer.cancel()
    await asyncio.gather(consumer, return_exceptions=True)

    assert closed.is_set()
    assert asyncio.all_tasks() - before == set()


async def test_closing_the_stream_early_closes_the_source() -> None:
    closed = asyncio.Event()

    async def source() -> AsyncIterator[str]:
        try:
            yield "one"
            await asyncio.sleep(3600)
            yield "two"
        finally:
            closed.set()

    stream = with_heartbeat(source(), INTERVAL)
    assert await anext(stream) == "one"
    assert await anext(stream) == SSE_HEARTBEAT_FRAME
    await stream.aclose()  # type: ignore[attr-defined]

    assert closed.is_set()
