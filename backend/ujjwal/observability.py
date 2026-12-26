"""Structured JSON logging and privacy-safe Sentry integration (Phase 6)."""

from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone
from typing import Any

REDACTED_KEYS = frozenset(
    {
        "authorization",
        "password",
        "secret",
        "token",
        "id_token",
        "access_token",
        "api_key",
        "groq_api_key",
        "dsn",
        "email",
        "cookie",
    }
)


def sanitize_fields(fields: dict[str, Any]) -> dict[str, Any]:
    """Redact any potentially sensitive keys before emitting structured logs."""
    cleaned: dict[str, Any] = {}
    for key, value in fields.items():
        if key.strip().casefold() in REDACTED_KEYS:
            cleaned[key] = "[REDACTED]"
        else:
            cleaned[key] = value
    return cleaned


class JsonLogFormatter(logging.Formatter):
    """Single-line JSON formatter suitable for container log collectors."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        extra = getattr(record, "structured", None)
        if isinstance(extra, dict):
            payload.update(sanitize_fields(extra))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str | None = None) -> logging.Logger:
    """Configure root structured JSON logging for the SilentLeak backend."""
    resolved = (level or os.getenv("LOG_LEVEL", "INFO")).upper()
    root = logging.getLogger("silentleak")
    root.setLevel(getattr(logging, resolved, logging.INFO))
    if not any(isinstance(h.formatter, JsonLogFormatter) for h in root.handlers):
        handler = logging.StreamHandler()
        handler.setFormatter(JsonLogFormatter())
        root.addHandler(handler)
    root.propagate = False
    return root


def init_sentry(dsn: str | None = None) -> bool:
    """Initialize Sentry with PII disabled when SENTRY_DSN is configured."""
    resolved_dsn = (dsn if dsn is not None else os.getenv("SENTRY_DSN", "")).strip()
    if not resolved_dsn:
        return False
    try:
        import sentry_sdk  # type: ignore[import-not-found]
    except ImportError:
        return False
    try:
        sample_rate = float(os.getenv("SENTRY_TRACES_SAMPLE_RATE", "0.05"))
    except ValueError:
        sample_rate = 0.05
    sentry_sdk.init(
        dsn=resolved_dsn,
        send_default_pii=False,
        traces_sample_rate=max(0.0, min(1.0, sample_rate)),
        environment=os.getenv("SILENTLEAK_ENV", "production"),
    )
    return True
