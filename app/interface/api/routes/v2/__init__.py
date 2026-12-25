"""`/api/v2` chat routers, one per resource; their order is the OpenAPI path order."""

from __future__ import annotations

from app.interface.api.routes.v2 import (
    account,
    channels,
    exports,
    images,
    memory,
    preferences,
    threads,
    turns,
)

ROUTERS = tuple(
    module.router
    for module in (turns, channels, images, threads, preferences, memory, exports, account)
)
