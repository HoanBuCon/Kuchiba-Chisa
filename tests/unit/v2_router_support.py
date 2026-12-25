"""Mounts the `/api/v2` chat routers and swaps the runtime every one of them reads."""

from __future__ import annotations

from fastapi import FastAPI

from app.interface.api.routes import v2
from app.interface.api.routes.v2 import channels, memory, threads, turns

RUNTIME_ROUTERS = (turns, channels, threads, memory)


def mount_v2(app: FastAPI) -> None:
    for router in v2.ROUTERS:
        app.include_router(router, prefix="/api/v2")


def use_runtime(monkeypatch, get_runtime) -> None:
    for module in RUNTIME_ROUTERS:
        monkeypatch.setattr(module, "get_chat_turn_runtime", get_runtime)
