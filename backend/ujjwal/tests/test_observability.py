"""Unit tests for Phase 6 structured logging and Sentry hooks."""

from __future__ import annotations

import json
import logging

from backend.ujjwal.observability import JsonLogFormatter, init_sentry, sanitize_fields


def test_sanitize_fields_redacts_secrets():
    cleaned = sanitize_fields(
        {
            "method": "GET",
            "status_code": 200,
            "authorization": "Bearer secret",
            "password": "pw",
            "api_key": "k",
            "email": "a@b.com",
        }
    )
    assert cleaned["method"] == "GET"
    assert cleaned["status_code"] == 200
    assert cleaned["authorization"] == "[REDACTED]"
    assert cleaned["password"] == "[REDACTED]"
    assert cleaned["api_key"] == "[REDACTED]"
    assert cleaned["email"] == "[REDACTED]"


def test_json_log_formatter_outputs_valid_json():
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="silentleak",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="http_request",
        args=(),
        exc_info=None,
    )
    record.structured = {"path": "/api/alerts", "status_code": 200, "token": "abc"}
    parsed = json.loads(formatter.format(record))
    assert parsed["message"] == "http_request"
    assert parsed["path"] == "/api/alerts"
    assert parsed["status_code"] == 200
    assert parsed["token"] == "[REDACTED]"


def test_init_sentry_noop_without_dsn(monkeypatch):
    monkeypatch.delenv("SENTRY_DSN", raising=False)
    assert init_sentry() is False
