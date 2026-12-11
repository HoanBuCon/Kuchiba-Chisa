from __future__ import annotations

from functools import lru_cache
from typing import Literal, Optional

from pydantic import Field, HttpUrl, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

# Served by the auth routes; an empty redirect URI defaults to it under PUBLIC_APP_URL.
OAUTH_CALLBACK_PATH = "/api/v1/auth/{provider}/callback"
PROVIDERS = ("google", "discord")


class Settings(BaseSettings):
    """
    Centralized application configuration loaded from environment variables.
    Validated at startup via Pydantic — fail-fast on misconfiguration.
    No environment variable reads anywhere else in the codebase.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # ── SSE Streaming Lifecycle ────────────────────────────────
    SSE_MAX_QUEUE_SIZE: int = 100
    SSE_TIMEOUT: int = 120
    # Below Cloudflare's 100 s idle limit, so a slow turn never ends in a 524.
    SSE_HEARTBEAT_SECONDS: float = Field(default=15.0, ge=1.0, le=60.0)
    THINKING_LOOP_TIMEOUT: int = 25

    # ── Application ────────────────────────────────────────────
    APP_ENV: Literal["development", "production", "test"] = "development"
    APP_PORT: int = Field(default=8000, ge=1, le=65535)
    APP_HOST: str = "0.0.0.0"
    WEB_CONCURRENCY: int = Field(default=2, ge=1, le=16)
    APP_DEBUG: bool = False
    SECRET_KEY: str = Field(min_length=32)
    # Entity image links (KNW-010) are signed with SECRET_KEY and stop working after this.
    IMAGE_URL_TTL_SECONDS: int = Field(default=900, ge=60, le=86_400)

    # ── PostgreSQL ─────────────────────────────────────────────
    DATABASE_URL: str  # postgresql+asyncpg://user:pass@host:port/db

    # ── Redis ──────────────────────────────────────────────────
    REDIS_URL: str = "redis://localhost:6379/0"
    REDIS_PASSWORD: Optional[str] = None
    REDIS_USERNAME: str = "chisa"

    # ── Qdrant ─────────────────────────────────────────────────
    QDRANT_URL: str = "http://localhost:6333"
    QDRANT_API_KEY: Optional[str] = None
    QDRANT_EMBEDDING_DIM: int = 384

    # ── Ingestion data plane (ING-007) ─────────────────────────
    # v2 ingestion artifacts (bronze/silver/gold); keys inside are relative to this root (ING-007).
    INGESTION_DATA_DIR: str = "data/ingestion"
    # Hugging Face cache holding the embedding tokenizer; None uses the library default.
    INGESTION_TOKENIZER_CACHE_DIR: str | None = None

    # ── LLM — Provider ─────────────────────────────────────────
    LLM_PROVIDER: Literal["groq", "gemini", "deepseek"] = Field(
        default="deepseek", validation_alias="LLM_PROVIDER"
    )
    LLM_ENABLED_PROVIDERS: str = "deepseek"
    LLM_FALLBACK_PROVIDERS: str = ""
    LLM_CALL_MAX_ATTEMPTS: int = Field(default=2, ge=1, le=2)
    LLM_RETRY_LIMIT: int = Field(default=1, ge=0, le=1)
    LLM_RETRY_BASE_SECONDS: float = Field(default=0.2, ge=0.0, le=5.0)
    LLM_RETRY_MAX_SECONDS: float = Field(default=1.0, ge=0.0, le=10.0)
    LLM_REQUEST_DEADLINE_SECONDS: float = Field(default=60.0, gt=0, le=180.0)
    LLM_CALL_TIMEOUT_SECONDS: float = Field(default=30.0, gt=0, le=120.0)
    LLM_FIRST_TOKEN_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=60.0)
    LLM_CONNECT_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0, le=30.0)
    LLM_BULKHEAD_WAIT_SECONDS: float = Field(default=0.25, ge=0.0, le=5.0)
    LLM_DEEPSEEK_CONCURRENCY: int = Field(default=4, ge=1, le=16)
    LLM_GEMINI_CONCURRENCY: int = Field(default=2, ge=1, le=16)
    LLM_GROQ_CONCURRENCY: int = Field(default=2, ge=1, le=16)
    LLM_DEEPSEEK_PURPOSES: str = "*"
    LLM_GEMINI_PURPOSES: str = "*"
    LLM_GROQ_PURPOSES: str = "*"
    LLM_BREAKER_FAILURE_THRESHOLD: int = Field(default=3, ge=1, le=20)
    LLM_BREAKER_RECOVERY_SECONDS: float = Field(default=15.0, gt=0, le=300.0)


    # ── LLM — Groq ─────────────────────────────────────────────
    GROQ_API_KEY: Optional[str] = None
    GROQ_MODEL: str = "llama-3.1-8b-instant"
    GROQ_MAX_TOKENS: int = 2048
    GROQ_TEMPERATURE: float = Field(default=0.8, ge=0.0, le=2.0)
    GROQ_TIMEOUT: int = 30

    # ── LLM — Gemini ─────────────────────────────────────────────
    GEMINI_API_KEY: Optional[str] = None
    GEMINI_MODEL: str = "gemini-flash-lite"
    GEMINI_MAX_TOKENS: int = 8192
    GEMINI_TEMPERATURE: float = Field(default=0.8, ge=0.0, le=2.0)
    GEMINI_TIMEOUT: int = 30

    # ── LLM — DeepSeek ──────────────────────────────────────────
    DEEPSEEK_API_KEY: Optional[str] = None
    DEEPSEEK_MODEL: str = "deepseek-v4-flash"
    DEEPSEEK_VISION_MODEL: str = "deepseek-v4-flash-vision-exp"
    DEEPSEEK_MAX_TOKENS: int = 8192
    DEEPSEEK_TEMPERATURE: float = Field(default=0.8, ge=0.0, le=2.0)
    DEEPSEEK_TIMEOUT: int = 60
    DEEPSEEK_BASE_URL: str = "https://api.deepseek.com"
    DEEP_THINKING: bool = True
    # ── Request admission limits (SEC-05 / SEC-API-003) ──
    CHAT_MAX_MESSAGE_CHARS: int = Field(default=4_000, ge=1, le=20_000)
    COMMUNITY_MAX_HISTORY_MESSAGES: int = Field(default=20, ge=1, le=100)
    COMMUNITY_MAX_MESSAGE_CHARS: int = Field(default=4_000, ge=1, le=20_000)
    COMMUNITY_MAX_REPLY_CONTEXT_CHARS: int = Field(default=1_000, ge=1, le=10_000)
    COMMUNITY_MAX_IDENTIFIER_CHARS: int = Field(default=128, ge=1, le=512)
    COMMUNITY_MAX_TIMESTAMP_CHARS: int = Field(default=64, ge=1, le=256)
    VISION_MAX_IMAGES: int = Field(default=4, ge=1, le=4)
    VISION_MAX_IMAGE_BYTES: int = Field(default=10 * 1024 * 1024, ge=1_024)
    VISION_MAX_IMAGE_URL_CHARS: int = Field(default=2_048, ge=64, le=16_384)
    VISION_MAX_TOTAL_DECODED_BYTES: int = Field(default=40 * 1024 * 1024, ge=1_024)
    API_MAX_REQUEST_BODY_BYTES: int = Field(default=60 * 1024 * 1024, ge=1_024)
    # Lifts the Discord CDN allowlist for image URLs; never allowed in production (SEC-05).
    VISION_ALLOW_ALL_DOMAINS: bool = False
    VISION_STORAGE_MAX_MB: int = 1024
    VISION_STORAGE_BACKEND: str = "local"  # "local" | "s3" | "r2" | "minio" | "cloudinary"
    VISION_LOCAL_STORAGE_DIR: str = "app/static/uploads"
    VISION_STORAGE_BASE_URL: str = "/static/uploads"

    # ── S3 / Cloudflare R2 / MinIO Object Storage (Optional) ───
    VISION_S3_BUCKET: Optional[str] = None
    VISION_S3_REGION: str = "auto"
    VISION_S3_ENDPOINT_URL: Optional[str] = None  # e.g. https://<account_id>.r2.cloudflarestorage.com or MinIO URL
    VISION_S3_ACCESS_KEY: Optional[str] = None
    VISION_S3_SECRET_KEY: Optional[str] = None
    VISION_S3_PUBLIC_DOMAIN: Optional[str] = None  # e.g. https://cdn.mysite.com

    # ── Cloudinary Image Hosting (Optional) ────────────────────
    CLOUDINARY_CLOUD_NAME: Optional[str] = None
    CLOUDINARY_API_KEY: Optional[str] = None
    CLOUDINARY_API_SECRET: Optional[str] = None

    # ── Embeddings & Semantic Router ───────────────────────────
    OPENAI_API_KEY: Optional[str] = None
    EMBEDDING_MODEL: str = "intfloat/multilingual-e5-small"
    EMBEDDING_DIMENSION: int = Field(default=384, ge=1, le=4096)
    # Models live only in the inference service; the API and worker call it (KNW-007).
    INFERENCE_URL: str = "http://127.0.0.1:8090"
    INFERENCE_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=60)
    INFERENCE_MAX_BATCH: int = Field(default=8, ge=1, le=64)
    INTENT_SEMANTIC_THRESHOLD: float = 0.65
    # RAG-05 remote reranking is opt-in until a provider key and data-processing
    # approval are explicitly provisioned. Local artifacts remain explicit too.
    RERANKER_PROVIDER: Literal["disabled", "voyage", "jina", "cohere", "local"] = "disabled"
    # Second reranker if the primary fails ("local" needs RERANKER_MODEL); empty keeps fused order.
    RERANKER_FALLBACK: Literal["", "local"] = ""
    RERANKER_API_MODEL: str = "rerank-3-lite"
    RERANKER_API_MAX_DOCUMENTS: int = Field(default=15, ge=1, le=15)
    VOYAGE_API_KEY: str | None = None
    JINA_API_KEY: str | None = None
    COHERE_API_KEY: str | None = None
    RERANKER_MODEL: str | None = None
    RERANKER_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0, le=10)
    RERANKER_BATCH_SIZE: int = Field(default=16, ge=1, le=64)

    # ── Search API Keys (Optional Free Tiers) ──────────────────
    TAVILY_API_KEY: Optional[str] = None
    SERPER_API_KEY: Optional[str] = None
    ENABLE_PAID_SEARCH: bool = False
    # B-1: SSRF-safe deep page fetch budget for untrusted search-result URLs.
    WEB_FETCH_MAX_BYTES: int = Field(default=1_000_000, ge=16_384, le=5_000_000)
    WEB_FETCH_MAX_REDIRECTS: int = Field(default=3, ge=0, le=5)
    WEB_FETCH_TIMEOUT_SECONDS: float = Field(default=3.5, gt=0, le=10.0)

    # ── JWT ────────────────────────────────────────────────────
    JWT_SECRET: str = Field(min_length=32)
    JWT_ALGORITHM: str = "HS256"
    JWT_EXPIRE_MINUTES: int = 60
    JWT_REFRESH_EXPIRE_DAYS: int = 7
    JWT_ISSUER: str = "kuchiba-chisa"
    JWT_AUDIENCE: str = "kuchiba-chisa-api"
    DISCORD_WORKLOAD_JWT_SECRET: str = Field(min_length=32)
    DISCORD_WORKLOAD_JWT_ISSUER: str = "kuchiba-chisa-discord"

    # ── User accounts (email/password + Google OIDC) ───────────
    ACCOUNT_ACCESS_TOKEN_MINUTES: int = Field(default=15, ge=1, le=60)
    # Secure cookies require HTTPS; only development over plain http may disable it.
    AUTH_COOKIE_SECURE: bool = True
    AUTH_RATE_LIMIT_PER_MINUTE: int = Field(default=10, ge=1, le=1_000)
    AUTH_LOGIN_PER_EMAIL_PER_MINUTE: int = Field(default=5, ge=1, le=100)
    # Public origin of the web app (used for post-OAuth redirects), e.g. https://chisa.example.com
    PUBLIC_APP_URL: str = "http://localhost:5173"
    GOOGLE_OAUTH_CLIENT_ID: str | None = None
    GOOGLE_OAUTH_CLIENT_SECRET: SecretStr | None = None
    # Must exactly match an authorized redirect URI in Google Cloud Console; empty means
    # PUBLIC_APP_URL + /api/v1/auth/google/callback.
    GOOGLE_OAUTH_REDIRECT_URI: str | None = None
    GOOGLE_OAUTH_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=30.0)
    # Cloudflare Turnstile human check on sign-in, account e-mails and a guest's first chat turn.
    # Off by default so dev and tests need no keys; enabling it requires both keys.
    TURNSTILE_ENABLED: bool = False
    TURNSTILE_SITE_KEY: str | None = None
    TURNSTILE_SECRET_KEY: SecretStr | None = None
    TURNSTILE_TIMEOUT_SECONDS: float = Field(default=5.0, gt=0, le=15.0)
    # Discord OAuth2 login/linking (IAM-005/006). The redirect URI must exactly match one
    # registered in the Discord developer portal; empty means
    # PUBLIC_APP_URL + /api/v1/auth/discord/callback.
    DISCORD_OAUTH_CLIENT_ID: str | None = None
    DISCORD_OAUTH_CLIENT_SECRET: SecretStr | None = None
    DISCORD_OAUTH_REDIRECT_URI: str | None = None
    DISCORD_OAUTH_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=30.0)

    # ── Account e-mail (verification + password reset, SMTP) ───
    # E-mailed secrets are random 256-bit values; only SHA-256 is stored.
    EMAIL_VERIFICATION_TTL_HOURS: int = Field(default=24, ge=1, le=72)
    PASSWORD_RESET_TTL_MINUTES: int = Field(default=30, ge=5, le=120)
    # Per account and purpose: minimum gap between e-mails, and max per 24 hours.
    ACCOUNT_EMAIL_COOLDOWN_SECONDS: int = Field(default=60, ge=10, le=3_600)
    ACCOUNT_EMAIL_DAILY_LIMIT: int = Field(default=5, ge=1, le=50)
    # Application-wide ceiling on account e-mails per UTC day (Redis; fail-closed).
    EMAIL_DAILY_GLOBAL_LIMIT: int = Field(default=300, ge=1, le=100_000)
    # Transactional provider via SMTP. Empty SMTP_HOST disables e-mail and with it
    # password registration, verification resend and password reset.
    SMTP_HOST: str = ""
    SMTP_PORT: int = Field(default=587, ge=1, le=65_535)
    SMTP_SECURITY: Literal["starttls", "ssl"] = "starttls"
    SMTP_USERNAME: str = ""
    SMTP_PASSWORD: SecretStr | None = None
    SMTP_FROM: str = ""
    SMTP_TIMEOUT_SECONDS: float = Field(default=10.0, gt=0, le=60.0)

    # ── LLM cost / abuse quotas (per UTC day; Redis; fail-closed) ─
    # Applied once per chat request (POST /chat, /chat/stream, /community/chat).
    CHAT_QUOTA_ENABLED: bool = True
    # v2 chat is the default path (R6-05a); CHAT_V2_ENABLED=false is the rollback to v1 and needs
    # KNOWLEDGE_CORPUS_VERSION when on.
    CHAT_V2_ENABLED: bool = True
    # RESONA v3 (EMO-009): prompt and caption show emotion decayed to now; the DB row is untouched.
    RESONA_V3_DECAY_ON_READ: bool = True
    # RESONA v3 (EMO-001, EMO-008): trust and attachment follow behaviour-act buckets, a negative
    # ratio and a peak-based absence floor; off keeps the legacy engine deltas.
    RESONA_V3_RELATIONSHIP: bool = True
    # RESONA v3 mood (EMO-001): a valence axis computed in code and directive hysteresis.
    RESONA_V3_MOOD: bool = True
    # RESONA v3 appraisal (EMO-002): the Composer labels `{user_act, strength}` and code derives the
    # emotion delta; off keeps the four-field sentiment and the legacy engine matrix.
    RESONA_V3_APPRAISAL: bool = True
    # RESONA v3 (EMO-002): a separate persona-free call labels the act, so the message cannot steer
    # its own label; needs RESONA_V3_APPRAISAL and costs one extra flash call per replied turn.
    RESONA_V3_SEPARATE_LABELLER: bool = True
    # After the reply is streamed, the emotion commit waits this long for the label, then no change.
    RESONA_LABELLER_COMMIT_WAIT_SECONDS: float = Field(default=3.0, ge=0.0, le=30.0)
    # Advanced RAG v2.1 S1+S2: the understanding call also plans sub-queries, searched in parallel.
    ADV_SUBQUERIES: bool = True
    # Advanced RAG v2.1 slice S3 (ADV-006, ADV-011): both off keeps the prompt byte-identical.
    ADV_CONTEXT_PACKER: bool = True
    ADV_PARENT_EXPANSION: bool = True
    # Advanced RAG v2.1 slice S4 (ADV-007, ADV-012): a deterministic widening, then one Refine call.
    ADV_CORRECTIVE: bool = True
    # RESONA v3 ambient (EMO-006): prompt mood = baseline + personal deviation + weight * room
    # deviation; off keeps the room mood overwriting the speaker's channels.
    RESONA_V3_AMBIENT_BLEND: bool = True
    RESONA_AMBIENT_WEIGHT_JOY: float = Field(default=0.5, ge=0.0, le=1.0)
    RESONA_AMBIENT_WEIGHT_SADNESS: float = Field(default=0.4, ge=0.0, le=1.0)
    RESONA_AMBIENT_WEIGHT_IRRITATION: float = Field(default=0.3, ge=0.0, le=1.0)
    RESONA_AMBIENT_WEIGHT_SHYNESS: float = Field(default=0.2, ge=0.0, le=1.0)
    RESONA_AMBIENT_WEIGHT_CURIOSITY: float = Field(default=0.5, ge=0.0, le=1.0)
    RESONA_AMBIENT_WEIGHT_COMFORT: float = Field(default=0.5, ge=0.0, le=1.0)
    RESONA_AMBIENT_STIMULUS_GAIN: float = Field(default=1.5, ge=1.0, le=3.0)
    # Advanced RAG v2.1 S5 (ADV-013): web snippets as untrusted context, never canon; theory
    # questions always search, canon ones only on a stated need. Needs ENABLE_PAID_SEARCH and a
    # search key; hosts outside the tier lists are dropped.
    ADV_WEB: bool = True
    # Legacy allowlist: when changed from this default it replaces the tier lists below (wiki tier).
    ADV_WEB_ALLOWED_DOMAINS: str = "wutheringwaves.kurogames.com,wutheringwaves.fandom.com"
    # Web trust tiers (citations v2); community entries are host/path-prefix, e.g. reddit.com/r/X.
    ADV_WEB_OFFICIAL_DOMAINS: str = "wutheringwaves.kurogames.com"
    ADV_WEB_WIKI_DOMAINS: str = "wutheringwaves.fandom.com"
    ADV_WEB_COMMUNITY_SOURCES: str = (
        "reddit.com/r/WutheringWaves,vsbattles.com/threads/wuthering-waves-discussion-thread.168352"
    )
    # Citations v2 (GRD-001, ADV-013): server-numbered [n] in answers and structured web sources.
    CHAT_CITATIONS_V2: bool = True
    # Outer waits; the provider's own timeout (TAVILY_TIMEOUT_SECONDS) must stay below the base.
    ADV_WEB_TIMEOUT_SECONDS: float = Field(default=3.5, gt=0, le=10.0)
    # Searches a turn depends on (theory, required need) run beside retrieval and may wait longer.
    ADV_WEB_PATIENT_TIMEOUT_SECONDS: float = Field(default=4.0, gt=0, le=10.0)
    TAVILY_TIMEOUT_SECONDS: float = Field(default=3.0, gt=0, le=10.0)
    ADV_WEB_MAX_RESULTS: int = Field(default=3, ge=1, le=5)
    # Theory questions keep more hits so community posts and wiki pages both fit.
    ADV_WEB_THEORY_MAX_RESULTS: int = Field(default=5, ge=1, le=5)
    # News and theory results go stale in hours; canon lookups only change with a game version.
    ADV_WEB_CACHE_TTL_SECONDS: int = Field(default=3_600, ge=0, le=86_400)
    ADV_WEB_CANON_CACHE_TTL_SECONDS: int = Field(default=86_400, ge=0, le=604_800)
    # Short-term context of a v2 turn: the newest turns that fit this window (CONV-002).
    CHAT_HISTORY_TOKEN_BUDGET: int = Field(default=1_500, ge=200, le=16_000)
    # Turns not yet summarized beyond this many tokens queue a rolling summary (CONV-003).
    # Below the window, so a turn is summarized before it leaves the prompt.
    CHAT_SUMMARY_TRIGGER_TOKENS: int = Field(default=1_200, ge=100, le=16_000)
    # USD per million tokens for the turn cost estimate (COST-001): deepseek-flash peak prices
    # from api-docs.deepseek.com/quick_start/pricing, read 2026-11-15 (off-peak is half).
    LLM_PRICE_INPUT_PER_MTOK: float = Field(default=0.3, ge=0.0)
    LLM_PRICE_CACHED_INPUT_PER_MTOK: float = Field(default=0.006, ge=0.0)
    LLM_PRICE_OUTPUT_PER_MTOK: float = Field(default=1.2, ge=0.0)
    # Agentic turn budget (AGT-006). Model calls include the Composer's one.
    AGENT_MAX_LLM_CALLS: int = Field(default=6, ge=2, le=12)
    AGENT_MAX_TOOL_CALLS: int = Field(default=8, ge=1, le=16)
    AGENT_DEADLINE_SECONDS: float = Field(default=30.0, gt=10.0, le=120.0)
    # How long an Agentic question to the user waits for the reply before it is dropped (AGT-008).
    AGENT_INTERRUPT_TTL_SECONDS: int = Field(default=600, ge=30, le=86_400)
    AGENT_MAX_PLANNER_TOKENS: int = Field(default=30_000, ge=2_000, le=200_000)
    # Hard cap of the estimated spend of one Agentic turn (COST-002).
    AGENT_MAX_COST_USD: float = Field(default=0.01, gt=0.0, le=1.0)
    # Agentic turns running at once in one process, apart from Advanced and companion (AGT-012).
    AGENT_MAX_CONCURRENT_TURNS: int = Field(default=4, ge=1, le=64)
    # The same limit across every process, kept in Redis; 0 turns it off (AGT-012).
    AGENT_MAX_CONCURRENT_TURNS_GLOBAL: int = Field(default=0, ge=0, le=1024)
    # Bounds the planner's input, which grows with every round (Elden Ring: 8 x 320).
    AGENT_MAX_RESULTS_PER_CALL: int = Field(default=6, ge=1, le=20)
    AGENT_MAX_RESULT_CHARS: int = Field(default=320, ge=80, le=2_000)
    # The corpus release v2 answers from, until automated publishing arrives in I5.
    KNOWLEDGE_CORPUS_VERSION: str = ""
    # Unverified Han-Viet aliases (KNW-009); on by default, turn off if the linking eval regresses.
    ENTITY_LINK_HAN_VIET: bool = True
    CHAT_MESSAGE_RATE_LIMIT_PER_MINUTE: int = Field(default=10, ge=1, le=600)
    QUOTA_WEB_ANON_PER_SUBJECT_DAILY: int = Field(default=30, ge=1)
    QUOTA_WEB_ANON_PER_IP_DAILY: int = Field(default=100, ge=1)
    QUOTA_WEB_ACCOUNT_PER_SUBJECT_DAILY: int = Field(default=150, ge=1)
    QUOTA_DISCORD_PER_SUBJECT_DAILY: int = Field(default=50, ge=1)
    QUOTA_DISCORD_PER_GUILD_DAILY: int = Field(default=500, ge=1)
    # Independent pools so abuse of one surface cannot exhaust the others.
    QUOTA_POOL_WEB_ANON_DAILY: int = Field(default=3_000, ge=1)
    QUOTA_POOL_WEB_ACCOUNT_DAILY: int = Field(default=3_000, ge=1)
    QUOTA_POOL_DISCORD_DAILY: int = Field(default=3_000, ge=1)

    # ── Rate Limiting ──────────────────────────────────────────
    RATE_LIMIT_PER_MINUTE: int = 60
    RATE_LIMIT_LOCAL_FALLBACK_MAX_KEYS: int = Field(default=10_000, ge=100, le=100_000)
    RATE_LIMIT_IP_ANOMALY_PER_MINUTE: int = Field(default=120, ge=1, le=10_000)
    ANONYMOUS_SESSION_RATE_LIMIT_PER_MINUTE: int = Field(default=10, ge=1, le=1_000)
    TRUSTED_PROXY_CIDRS: str = ""

    # Workers
    WORKER_CONCURRENCY: int = Field(default=1, ge=1, le=4)
    WORKER_LEASE_SECONDS: int = Field(default=300, ge=30, le=3_600)
    WORKER_POLL_SECONDS: float = Field(default=1.0, ge=0.1, le=30.0)
    WORKER_SHUTDOWN_GRACE_SECONDS: float = Field(default=30.0, ge=1.0, le=300.0)
    # Monitor URLs embed an access token, so they are kept out of logs and reprs.
    WORKER_HEARTBEAT_URL: SecretStr | None = None
    WORKER_HEARTBEAT_INTERVAL_SECONDS: float = Field(default=300.0, ge=30.0, le=3_600.0)
    WORKER_RETRY_BASE_SECONDS: float = Field(default=2.0, ge=0.1, le=300.0)
    WORKER_RETRY_MAX_SECONDS: float = Field(default=300.0, ge=1.0, le=3_600.0)
    # On by default (ADR-0010); it costs one LLM call per active member each week (MEM-010).
    MEMORY_REFLECTION_ENABLED: bool = True
    MEMORY_REFLECTION_CHECK_INTERVAL_SECONDS: float = Field(default=3_600.0, ge=60.0, le=86_400.0)
    # Guest threads live 30 days by default (SEC-DATA-003); on by default because it is erasure.
    GUEST_RETENTION_ENABLED: bool = True
    GUEST_RETENTION_DAYS: int = Field(default=30, ge=1, le=365)
    GUEST_RETENTION_INTERVAL_SECONDS: float = Field(default=3_600.0, ge=60.0, le=86_400.0)
    GUEST_RETENTION_BATCH_SIZE: int = Field(default=200, ge=1, le=5_000)
    GUEST_RETENTION_MAX_BATCHES_PER_SWEEP: int = Field(default=50, ge=1, le=1_000)
    # Discord interaction log (metadata only) shares the sweep cadence above (SEC-3).
    DISCORD_INTERACTION_RETENTION_ENABLED: bool = True
    DISCORD_INTERACTION_RETENTION_DAYS: int = Field(default=30, ge=1, le=365)

    # ── Prompt Budget ──────────────────────────────────────────
    PROMPT_BUDGET_SMALL_TALK: int = 5000
    PROMPT_BUDGET_RAG: int = 8000
    PROMPT_BUDGET_LOOP: int = 12000
    PROMPT_CHARS_PER_TOKEN: int = 2
    PROMPT_FLEX_RATIO: float = Field(default=0.08, ge=0.0, le=0.25)
    PROMPT_SKELETON_HEADROOM: float = Field(default=0.05, ge=0.0, le=0.25)
    PROMPT_HISTORY_MIN_TURNS: int = Field(default=4, ge=1, le=20)
    PROMPT_REALLOCATE_EMPTY: bool = True
    MAX_RESPONSE_TOKENS: int = 20000
    LLM_OUTPUT_MAX_RESPONSE_CHARS: int = Field(default=16_000, ge=1, le=80_000)

    # ── Application Logging (B-2) ──────────────────────────────
    # Empty disables the file sink (production: stdout + Docker log rotation).
    APP_LOG_FILE: str = ""
    APP_LOG_MAX_BYTES: int = Field(default=10 * 1024 * 1024, ge=1_048_576, le=104_857_600)
    APP_LOG_BACKUP_COUNT: int = Field(default=5, ge=1, le=20)
    # Development-only escape hatch; rejected in production by the validator below.
    LOG_UNSAFE_CONTENT_DEBUG: bool = False

    LORE_ANSWER_CACHE_TTL_SECONDS: int = Field(default=86_400, ge=60, le=604_800)
    LORE_ANSWER_CACHE_PROMPT_VERSION: str = Field(
        default="context-builder-v1", min_length=1, max_length=128
    )
    LORE_ANSWER_CACHE_GROUNDING_VERSION: str = Field(
        default="rag06-grounding-v3", min_length=1, max_length=128
    )

    # ── OpenTelemetry / OPS-02 ──
    OTEL_ENABLED: bool = False
    OTEL_SERVICE_NAME: str = Field(default="chisa-api", min_length=1, max_length=128)
    OTEL_EXPORTER_OTLP_ENDPOINT: HttpUrl | None = None
    OTEL_EXPORTER_OTLP_HEADERS: SecretStr | None = None
    OTEL_TRACE_SAMPLE_RATIO: float = Field(default=1.0, ge=0.0, le=1.0)
    OTEL_METRIC_EXPORT_INTERVAL_SECONDS: float = Field(default=30.0, ge=5.0, le=300.0)
    OTEL_EXPORT_TIMEOUT_SECONDS: float = Field(default=3.0, ge=0.1, le=30.0)
    OTEL_BSP_MAX_QUEUE_SIZE: int = Field(default=512, ge=64, le=4_096)
    OTEL_BSP_MAX_EXPORT_BATCH_SIZE: int = Field(default=128, ge=1, le=512)
    OTEL_BSP_SCHEDULE_DELAY_MS: int = Field(default=5_000, ge=100, le=60_000)
    OTEL_WORKER_QUEUE_SNAPSHOT_INTERVAL_SECONDS: float = Field(
        default=30.0, ge=5.0, le=300.0
    )

    # ── Derived Properties ─────────────────────────────────────
    @property
    def is_dev(self) -> bool:
        return self.APP_ENV == "development"

    @property
    def is_prod(self) -> bool:
        return self.APP_ENV == "production"

    @property
    def is_test(self) -> bool:
        return self.APP_ENV == "test"

    @property
    def email_delivery_enabled(self) -> bool:
        return bool(self.SMTP_HOST.strip() and self.SMTP_FROM.strip())

    @property
    def google_oauth_enabled(self) -> bool:
        return bool(
            self.GOOGLE_OAUTH_CLIENT_ID
            and self.GOOGLE_OAUTH_CLIENT_SECRET
            and self.GOOGLE_OAUTH_CLIENT_SECRET.get_secret_value()
            and self.GOOGLE_OAUTH_REDIRECT_URI
        )

    @property
    def discord_oauth_enabled(self) -> bool:
        return bool(
            self.DISCORD_OAUTH_CLIENT_ID
            and self.DISCORD_OAUTH_CLIENT_SECRET
            and self.DISCORD_OAUTH_CLIENT_SECRET.get_secret_value()
            and self.DISCORD_OAUTH_REDIRECT_URI
        )

    @field_validator("DATABASE_URL")
    @classmethod
    def validate_database_url(cls, v: str) -> str:
        if not v.startswith("postgresql"):
            raise ValueError("DATABASE_URL must be a PostgreSQL connection string")
        return v

    @model_validator(mode="after")
    def default_oauth_redirects(self) -> Settings:
        """An empty redirect URI follows the public origin, so a new domain changes one value."""
        origin = self.PUBLIC_APP_URL.rstrip("/")
        google, discord = (origin + OAUTH_CALLBACK_PATH.format(provider=name) for name in PROVIDERS)
        if not (self.GOOGLE_OAUTH_REDIRECT_URI or "").strip():
            self.GOOGLE_OAUTH_REDIRECT_URI = google
        if not (self.DISCORD_OAUTH_REDIRECT_URI or "").strip():
            self.DISCORD_OAUTH_REDIRECT_URI = discord
        return self

    @model_validator(mode="after")
    def validate_provider_timeout_below_outer(self) -> Settings:
        """The outer wait must not cut a provider call that would still have succeeded."""
        if self.TAVILY_TIMEOUT_SECONDS >= self.ADV_WEB_TIMEOUT_SECONDS:
            raise ValueError("TAVILY_TIMEOUT_SECONDS must be below ADV_WEB_TIMEOUT_SECONDS")
        return self

    @model_validator(mode="after")
    def validate_summary_trigger_below_window(self) -> Settings:
        if self.CHAT_SUMMARY_TRIGGER_TOKENS >= self.CHAT_HISTORY_TOKEN_BUDGET:
            raise ValueError("CHAT_SUMMARY_TRIGGER_TOKENS must be below CHAT_HISTORY_TOKEN_BUDGET")
        return self

    @model_validator(mode="after")
    def validate_request_admission_limits(self) -> Settings:
        """Ensure transport/body limits can carry the configured safe image quota."""
        max_encoded_image_bytes = 4 * ((self.VISION_MAX_IMAGE_BYTES + 2) // 3)
        min_total_decoded = self.VISION_MAX_IMAGES * self.VISION_MAX_IMAGE_BYTES
        if min_total_decoded > self.VISION_MAX_TOTAL_DECODED_BYTES:
            raise ValueError("VISION_MAX_TOTAL_DECODED_BYTES cannot be below the image quota")
        if self.VISION_MAX_IMAGES * max_encoded_image_bytes > self.API_MAX_REQUEST_BODY_BYTES:
            raise ValueError("API_MAX_REQUEST_BODY_BYTES cannot carry the configured image quota")
        if self.OTEL_BSP_MAX_EXPORT_BATCH_SIZE > self.OTEL_BSP_MAX_QUEUE_SIZE:
            raise ValueError("OTEL_BSP_MAX_EXPORT_BATCH_SIZE cannot exceed OTEL_BSP_MAX_QUEUE_SIZE")
        if self.OTEL_ENABLED and self.is_prod and self.OTEL_EXPORTER_OTLP_ENDPOINT is None:
            raise ValueError("OTEL_EXPORTER_OTLP_ENDPOINT is required when telemetry is enabled")
        if self.LOG_UNSAFE_CONTENT_DEBUG and not self.is_dev:
            raise ValueError("LOG_UNSAFE_CONTENT_DEBUG is only allowed in development")
        self._validate_turnstile()
        if self.is_prod:
            if self.VISION_ALLOW_ALL_DOMAINS:
                raise ValueError("VISION_ALLOW_ALL_DOMAINS must be disabled in production")
            protected_secrets = (
                self.SECRET_KEY,
                self.JWT_SECRET,
                self.DISCORD_WORKLOAD_JWT_SECRET,
            )
            if any(_is_placeholder_secret(secret) for secret in protected_secrets):
                raise ValueError("production secrets must not use template values")
            if not self.REDIS_PASSWORD:
                raise ValueError("REDIS_PASSWORD is required in production")
            if not self.QDRANT_API_KEY:
                raise ValueError("QDRANT_API_KEY is required in production")
            if self.DISCORD_WORKLOAD_JWT_SECRET == self.JWT_SECRET:
                raise ValueError("DISCORD_WORKLOAD_JWT_SECRET must differ from JWT_SECRET")
            if not self.AUTH_COOKIE_SECURE:
                raise ValueError("AUTH_COOKIE_SECURE must be enabled in production")
            if self.google_oauth_enabled and not (
                self.PUBLIC_APP_URL.startswith("https://")
                and str(self.GOOGLE_OAUTH_REDIRECT_URI).startswith("https://")
            ):
                raise ValueError(
                    "PUBLIC_APP_URL and GOOGLE_OAUTH_REDIRECT_URI must use https in production"
                )
            if self.discord_oauth_enabled and not (
                self.PUBLIC_APP_URL.startswith("https://")
                and str(self.DISCORD_OAUTH_REDIRECT_URI).startswith("https://")
            ):
                raise ValueError(
                    "PUBLIC_APP_URL and DISCORD_OAUTH_REDIRECT_URI must use https in production"
                )
            oauth_secrets = (self.GOOGLE_OAUTH_CLIENT_SECRET, self.DISCORD_OAUTH_CLIENT_SECRET)
            for oauth_secret in oauth_secrets:
                secret = oauth_secret.get_secret_value() if oauth_secret else ""
                if secret and _is_placeholder_secret(secret):
                    raise ValueError("production secrets must not use template values")
            smtp_password = (
                self.SMTP_PASSWORD.get_secret_value() if self.SMTP_PASSWORD else ""
            )
            if smtp_password and _is_placeholder_secret(smtp_password):
                raise ValueError("production secrets must not use template values")
            if not self.CHAT_QUOTA_ENABLED:
                raise ValueError("CHAT_QUOTA_ENABLED must be enabled in production")
        return self

    def _validate_turnstile(self) -> None:
        if not self.TURNSTILE_ENABLED:
            return
        secret = self.TURNSTILE_SECRET_KEY.get_secret_value() if self.TURNSTILE_SECRET_KEY else ""
        site_key = (self.TURNSTILE_SITE_KEY or "").strip()
        if not site_key or not secret.strip():
            raise ValueError("TURNSTILE_SITE_KEY and TURNSTILE_SECRET_KEY are required")
        if self.is_prod and (_is_placeholder_secret(secret) or _is_placeholder_secret(site_key)):
            raise ValueError("production secrets must not use template values")

    @property
    def turnstile_site_key(self) -> str | None:
        """Public widget key, exposed to the web client only while the check is enforced."""
        return (self.TURNSTILE_SITE_KEY or "").strip() or None if self.TURNSTILE_ENABLED else None


def _is_placeholder_secret(value: str) -> bool:
    normalized = value.strip().lower()
    placeholder_markers = ("change_this", "replace_", "placeholder")
    return not normalized or any(marker in normalized for marker in placeholder_markers)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """
    Cached settings singleton. Use this throughout the codebase.
    Call invalidate_settings_cache() in tests to reset.
    """
    return Settings()


def invalidate_settings_cache() -> None:
    """For test isolation only."""
    get_settings.cache_clear()


# Module-level singleton for convenient imports
settings = get_settings()
