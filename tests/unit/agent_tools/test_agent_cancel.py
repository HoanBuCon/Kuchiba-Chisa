"""A client that leaves mid-loop must not leave the agent task running behind it (R-007)."""

import asyncio
from uuid import uuid4

from app.application.chat_turns import TurnRequest
from app.domain.models.thread import ChatMode
from tests.support.fakes import turn_service
from tests.unit.test_chat_turns import Composer, Flow, Threads


class SlowToStop:
    """A loop whose cleanup needs the event loop once more after it is cancelled."""

    def __init__(self) -> None:
        self.started = asyncio.Event()
        self.cleaned = False

    async def run(self, question, budget, progress=None, *, resume=None, can_ask=False):
        self.started.set()
        try:
            await asyncio.Event().wait()
        finally:
            # Several loop turns, so only an awaited task can finish this before the consumer.
            for _ in range(20):
                await asyncio.sleep(0)
            self.cleaned = True


async def test_a_cancelled_consumer_waits_for_the_agent_task_to_stop() -> None:
    agent = SlowToStop()
    service = turn_service(Threads(), Flow(), Composer(), agent=agent)
    request = TurnRequest(
        owner="user-1",
        channel="web",
        message="Tacet Field là gì?",
        turn_id=uuid4(),
        mode_override=ChatMode.AGENTIC,
        can_use_agentic=True,
    )

    async def consume() -> None:
        async for _ in service.run(request):
            pass

    consumer = asyncio.create_task(consume())
    await asyncio.wait_for(agent.started.wait(), timeout=1)
    consumer.cancel()
    await asyncio.gather(consumer, return_exceptions=True)

    assert agent.cleaned
