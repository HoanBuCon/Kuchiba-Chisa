"""Mounts the `/api/v2` chat routers and swaps the runtime every one of them reads."""

from __future__ import annotations

from datetime import UTC, datetime

from fastapi import FastAPI

from app.application.dependencies import get_authz_service
from app.domain.models.rbac import AccountStatus, effective_permissions
from app.interface.api.routes import v2
from app.interface.api.routes.v2 import channels, memory, threads, turns

RUNTIME_ROUTERS = (turns, channels, threads, memory)


class CurrentAccounts:
    """Every account token is current and names an active member."""

    async def permissions_for_token(self, session, account_id, token_authz_ver):
        return effective_permissions(AccountStatus.ACTIVE, (), datetime.now(UTC))


def mount_v2(app: FastAPI) -> None:
    # Suites about revocation override this again with the real service.
    app.dependency_overrides[get_authz_service] = CurrentAccounts
    for router in v2.ROUTERS:
        app.include_router(router, prefix="/api/v2")


def use_runtime(monkeypatch, get_runtime) -> None:
    for module in RUNTIME_ROUTERS:
        monkeypatch.setattr(module, "get_chat_turn_runtime", get_runtime)
