from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.config.settings import Settings, settings
from app.infrastructure.cache.redis.redis_service import redis_service
from app.infrastructure.database.engine import connect_database, disconnect_database
from app.infrastructure.inference.contracts import EmbeddingGenerationError
from app.infrastructure.llm.gateway_factory import validate_llm_configuration
from app.infrastructure.logging.logger import configure_logging, get_logger
from app.infrastructure.observability import (
    configure_observability,
    operational_telemetry,
    shutdown_observability,
)
from app.infrastructure.vector.qdrant.qdrant_service import qdrant_service
from app.interface.api.routes import (
    admin_audit,
    admin_ingestion,
    admin_mfa,
    admin_roles,
    admin_session,
    auth,
    chat,
    chat_v2,
    community,
    discord_identity,
    guild_memory_v2,
    health,
)
from app.interface.middlewares.observability import ObservabilityMiddleware
from app.interface.middlewares.rate_limiter import RateLimitMiddleware
from app.interface.middlewares.request_body_limit import RequestBodyLimitMiddleware
from app.shared.utils.background_tasks import BackgroundTaskManager
from app.shared.utils.maintenance_tasks import MaintenanceTaskSupervisor

# Configure logging before anything else
configure_logging()
log = get_logger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = PROJECT_ROOT / "assets"
# False since ADR-0010 (v1 code stays until deletion); True rolls back, gating routes and warm-up.
V1_CHAT_ROUTES_MOUNTED = False


def chat_v2_configuration_errors(config: Settings) -> list[str]:
    """v2 is on by default, so a missing corpus release must stop a deploy, not fail each turn."""
    if config.CHAT_V2_ENABLED and not config.KNOWLEDGE_CORPUS_VERSION.strip():
        return ["CHAT_V2_ENABLED requires KNOWLEDGE_CORPUS_VERSION"]
    return []


# ─── Application Lifespan ────────────────────────────────────────────────────


def _warm_up_v1_entity_graph() -> None:
    """Only the v1 chat pipeline reads the entity graph, so skip it once v1 routes are gone."""
    if not V1_CHAT_ROUTES_MOUNTED:
        return
    try:
        from app.application.dependencies import container
        from app.domain.services.rag.entity_sync import sync_entities_dictionary

        sync_entities_dictionary()
        if hasattr(container, "entity_resolver") and container.entity_resolver:
            container.entity_resolver.load()
            log.info("Entity Knowledge Graph pre-loaded into RAM")
    except Exception as warmup_err:  # noqa: BLE001 - a failed v1 warm-up must not block startup
        log.warning("Warm-up routine warning", error_type=type(warmup_err).__name__)


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    """
    Manages the lifecycle of all infrastructure connections.
    Startup: connect and verify all services.
    Shutdown: gracefully close all connections.
    """
    log.info("[Chisa] Chisa API starting up...", env=settings.APP_ENV)
    configure_observability(settings)

    # ── Startup ──────────────────────────────────────────────────
    startup_errors: list[str] = []

    # PostgreSQL
    try:
        await connect_database()
    except Exception as e:
        startup_errors.append(f"PostgreSQL: {e}")
        log.error("PostgreSQL startup failed", error_type=type(e).__name__)

    # Redis
    redis_ok = await redis_service.health_check()
    if redis_ok:
        log.info("Redis connection verified ✓")
    else:
        startup_errors.append("Redis: health check failed")
        log.error("Redis startup health check failed")

    # Qdrant
    qdrant_ok = await qdrant_service.health_check(require_active_collections=True)
    if qdrant_ok:
        log.info("Qdrant connection and active collection aliases verified ✓")
    else:
        startup_errors.append("Qdrant: health check failed")
        log.error("Qdrant startup health check failed")

    # KNW-005: refuse an inference service serving another model or dimension.
    try:
        from app.application.dependencies import container

        await container.inference_embedder.ensure_compatible(settings.EMBEDDING_DIMENSION)
        log.info("Inference service model verified ✓", model=settings.EMBEDDING_MODEL)
    except EmbeddingGenerationError as error:
        startup_errors.append(f"Inference: {error}")
        log.error("Inference startup check failed", error_type=type(error).__name__)

    llm_config_errors = validate_llm_configuration(settings)
    startup_errors.extend(f"LLM configuration: {issue}" for issue in llm_config_errors)
    if not llm_config_errors:
        log.info("LLM provider capability configuration verified")

    startup_errors.extend(f"Chat v2: {issue}" for issue in chat_v2_configuration_errors(settings))
    if startup_errors and settings.is_prod:
        raise RuntimeError(f"Critical startup failures: {startup_errors}")
    elif startup_errors:
        log.warning("Non-fatal startup warnings (dev mode)", issues=startup_errors)

    _warm_up_v1_entity_graph()

    log.info("[Chisa] Chisa API ready", port=settings.APP_PORT)
    yield

    # ── Shutdown ─────────────────────────────────────────────────────────
    log.info("Shutting down Chisa API...")
    await MaintenanceTaskSupervisor.shutdown(grace_seconds=10.0)
    await BackgroundTaskManager.shutdown(timeout=10.0)
    await disconnect_database()
    await redis_service.disconnect()
    await qdrant_service.disconnect()
    shutdown_observability()

    from app.application.dependencies import container

    await container.aclose_http_clients()

    log.info("Chisa API shutdown complete")


# ─── FastAPI Application ──────────────────────────────────────────────────────


def create_app() -> FastAPI:
    app = FastAPI(
        title="Chisa AI — Backend API",
        description="Production-grade AI Girlfriend backend with RAG, mood engine, and memory.",
        version="0.1.0",
        docs_url="/docs" if not settings.is_prod else None,
        redoc_url="/redoc" if not settings.is_prod else None,
        openapi_url="/openapi.json" if not settings.is_prod else None,
        lifespan=lifespan,
    )

    # ── CORS ─────────────────────────────────────────────────────────
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:5174",
            "http://127.0.0.1:5174",
        ]
        if settings.is_dev
        else [],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # ── Rate Limiting ────────────────────────────────────────────────
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(RequestBodyLimitMiddleware)
    app.add_middleware(ObservabilityMiddleware, telemetry=operational_telemetry)

    # ── Routes ───────────────────────────────────────────────────
    app.include_router(health.router, tags=["System"])
    app.include_router(auth.router, prefix="/api/v1")

    # Public API routes.
    if V1_CHAT_ROUTES_MOUNTED:
        app.include_router(chat.router, prefix="/api/v1", tags=["Chat"])
        app.include_router(community.router, prefix="/api/v1", tags=["Community"])
    # app.include_router(users.router, prefix="/api/v1", tags=["Users"])

    app.include_router(admin_ingestion.router, prefix="/api/v1")
    app.include_router(chat_v2.router, prefix="/api/v2")
    app.include_router(guild_memory_v2.router, prefix="/api/v2")
    app.include_router(discord_identity.router, prefix="/api/v2")
    app.include_router(admin_roles.router, prefix="/api/v2")
    app.include_router(admin_audit.router, prefix="/api/v2")
    app.include_router(admin_mfa.router, prefix="/api/v2")
    app.include_router(admin_session.router, prefix="/api/v2")

    if ASSETS_DIR.is_dir():
        app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")
    else:
        log.warning(
            "Assets directory not found; /assets static route disabled", path=str(ASSETS_DIR)
        )

    uploads_static_dir = PROJECT_ROOT / "app" / "static" / "uploads"
    uploads_static_dir.mkdir(parents=True, exist_ok=True)
    app.mount(
        "/static/uploads", StaticFiles(directory=str(uploads_static_dir)), name="uploads_static"
    )

    return app


app = create_app()


# ─── Entry Point ─────────────────────────────────────────────────────────────


def start() -> None:
    import uvicorn

    uvicorn.run(
        "app.main:app",
        host=settings.APP_HOST,
        port=settings.APP_PORT,
        reload=settings.is_dev,
        log_level="debug" if settings.is_dev else "info",
        workers=1,
    )


if __name__ == "__main__":
    start()
