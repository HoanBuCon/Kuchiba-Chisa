# Changelog

All notable changes to Kuchiba Chisa are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses
[Semantic Versioning](https://semver.org/). Requirement IDs refer to the
[SRS v2](docs/SRS_Chisa_v2_Advanced_Agentic_RAG.md).

## [2.0.0] - 2026-12-25

First release of the v2 system (SRS v2.8.0), merged from `HBC` (PRs #21–#161).
v1 code paths stay in the tree behind flags that are now off by default.

### Added

- **Ingestion (ADR-0002):** wiki-only Bronze/Silver/Gold pipeline with a versioned corpus, knowledge
  store, fail-closed safety scan, data and retrieval gates, entity images, Tier B structured cards and
  unverified Han-Viet aliases (KNW-009).
- **Advanced RAG:** shared inference service, Qdrant 1.20 hybrid search, local or API reranking, query
  understanding with earlier turns, grounded Composer with bilingual claim checks, citations v2,
  natural lore answers from corpus and web, and the Advanced RAG v2.1 slices (ADR-0008).
- **Agentic mode (R4):** typed read-only tool registry, evidence ledger and a LangGraph plan-act-check
  loop with budgets, progress, bulkhead, interrupt and web search.
- **Memory (R5):** v2 turn memory through the outbox, core memory folding, reflection, token window and
  rolling thread summary; memory on by default for members.
- **RESONA emotion engine (ADR-0010):** appraisal by a separate labeller before the Composer,
  cause-first posture, reunion, quality-paced bond and the emotion eval suite.
- **Persona v2** with lane rules, safety boundaries and a deterministic backstop.
- **Identity and admin:** Argon2id passwords, RBAC, Discord login and linking, admin TOTP MFA and
  step-up, append-only admin audit chain, Admin Console, Cloudflare Turnstile and tunnel mode.
- **Reliability and observability:** Alembic as the sole schema owner, durable PostgreSQL workers,
  capability-aware LLM gateway with PII redaction, OpenTelemetry AI tracing (ADR-0007) and metrics.
- **Evaluation:** golden set v2.7 (202 cases, dev/holdout split) with LLM judge for groundedness and
  citations.
- Web chat and Discord bot on API v2, including images, community mode, `/link`, `/whoami`, `/mode`.

### Changed

- v2 flags are on by default; the web, Discord and API use the v2 turn API.
- Turn and emotion state commit together, threads are locked per turn and quota is refunded on failure.

### Removed

- Legacy ingestion, the visualizer, Celery configuration, early-repo Markdown lore and the v1
  `entities.json` alias list.

### Security

- P0–P4 review fixes, least-privilege database roles for the bot, dependency audits in CI for Python
  and both Node packages.

[2.0.0]: https://github.com/HoanBuCon/Kuchiba-Chisa/releases/tag/v2.0.0
