"""Allowlist content redaction for application logs (MON-013, STD-SEC-002).

Application logs are operational records, not a conversation store. Call sites
are expected to log metadata only (identifiers, counts, durations, flags,
enums). This processor is the backstop: a free-form value (string, bytes,
object) is kept only when its field *name* is a known safe metadata field, so a
new or misspelt field such as ``log.info(..., payload=text)`` is masked by
default instead of leaking until someone adds it to a denylist.

Numbers, booleans, None and structurally safe types (UUID, datetime, Enum) are
always kept. Mappings are redacted entry by entry. Secret-bearing names stay
masked even when they match a safe pattern.
"""

from __future__ import annotations

import datetime
import decimal
import enum
import uuid
from collections.abc import Mapping, Sequence
from typing import Any

from structlog.types import EventDict, WrappedLogger

# Keys that structlog, the stdlib bridge and our own processors add to every record.
FRAMEWORK_FIELDS = frozenset(
    {
        "event",
        "timestamp",
        "level",
        "logger",
        "logger_name",
        "service",
        "env",
        "trace_id",
        "span_id",
        "exc_info",
        "exception",
        "stack",
        "stack_info",
        "filename",
        "func_name",
        "lineno",
        "module",
        "process",
        "thread_name",
        "_record",
        "_from_structlog",
    }
)

# Fields that hold a closed vocabulary (names of components, modes, outcomes).
ENUM_FIELDS = frozenset(
    {
        "action",
        "auth_method",
        "best_tool",
        "bucket",
        "categories",
        "collection",
        "degraded",
        "endpoint",
        "failure_class",
        "failure_kind",
        "intents",
        "kind",
        "logical_collection",
        "method",
        "mode",
        "model",
        "outcome",
        "policy",
        "pool",
        "previous_collection",
        "provider",
        "purpose",
        "reaction",
        "rewrite_method",
        "role",
        "route",
        "rule_id",
        "scope",
        "search_target",
        "target_collection",
        "tool",
        "tool_name",
        "tools",
        "type",
    }
)

# Opaque handles and coordinates that identify a resource without describing it.
HANDLE_FIELDS = frozenset(
    {
        "actor",
        "cloud_name",
        "fingerprint",
        "hostname",
        "id",
        "lock_key",
        "source_revision",
        "task_key",
        "task_name",
        "url_host",
    }
)

SAFE_FIELD_NAMES = FRAMEWORK_FIELDS | ENUM_FIELDS | HANDLE_FIELDS

# Name shapes that denote metadata about a value rather than the value itself.
SAFE_FIELD_SUFFIXES = (
    "_id",
    "_ids",
    "_hash",
    "_fingerprint",
    "_ref",
    "_count",
    "_counts",
    "_chars",
    "_length",
    "_len",
    "_size",
    "_ms",
    "_seconds",
    "_tokens",
    "_type",
    "_kind",
    "_code",
    "_class",
    "_ratio",
    "_score",
    "_version",
    "_at",
)
SAFE_FIELD_PREFIXES = ("has_", "is_", "needs_", "use_")

# Any field name containing one of these fragments is treated as secret material.
REDACTED_FIELD_FRAGMENTS = ("password", "secret", "api_key", "authorization", "cookie")
SECRET_FIELD_NAMES = frozenset(
    {"access_token", "id_token", "refresh_token", "token", "nonce", "code_verifier"}
)

_STRUCTURALLY_SAFE_TYPES = (
    bool,
    int,
    float,
    decimal.Decimal,
    uuid.UUID,
    datetime.date,
    datetime.time,
    enum.Enum,
)


def _is_secret_field(name: str) -> bool:
    lowered = name.lower()
    return lowered in SECRET_FIELD_NAMES or any(f in lowered for f in REDACTED_FIELD_FRAGMENTS)


def _is_safe_field(name: str) -> bool:
    lowered = name.lower()
    if _is_secret_field(lowered):
        return False
    return (
        lowered in SAFE_FIELD_NAMES
        or lowered.endswith(SAFE_FIELD_SUFFIXES)
        or lowered.startswith(SAFE_FIELD_PREFIXES)
    )


def _size_marker(value: Any) -> str:
    if isinstance(value, str | bytes):
        return f"[redacted:{len(value)} chars]"
    if isinstance(value, Sequence):
        return f"[redacted:{len(value)} items]"
    return "[redacted]"


def _redact_value(name: str, value: Any) -> Any:
    if value is None or isinstance(value, _STRUCTURALLY_SAFE_TYPES):
        return value
    if isinstance(value, Mapping):
        return {key: _redact_value(str(key), item) for key, item in value.items()}
    return value if _is_safe_field(name) else _size_marker(value)


def redact_log_fields(
    logger: WrappedLogger,
    method_name: str,
    event_dict: EventDict,
) -> EventDict:
    """structlog processor that masks every free-form value not under a safe field name."""
    for key in list(event_dict):
        if key == "event" or key in FRAMEWORK_FIELDS:
            continue
        event_dict[key] = _redact_value(key, event_dict[key])
    return event_dict
