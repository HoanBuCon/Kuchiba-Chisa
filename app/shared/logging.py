"""Logger factory for every layer; sinks and processors are configured by infrastructure."""

from __future__ import annotations

import structlog


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """Return a structlog logger bound to a component name."""
    return structlog.get_logger(name)
