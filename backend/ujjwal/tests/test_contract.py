import json
import sqlite3
import time
from contextlib import closing

import httpx
import pytest

from .conftest import CSV, DATES, upload, vote


def test_documented_contract_and_auth(api):
    schema = api.get("/openapi.json").json()
    routes = schema["paths"]
    public = {"auth/login", "auth/guest", "auth/register"}
    protected = {
        "privacy/status": "get",
        "alerts": "get",
        "replay/{alert_id}": "get",
        "scan": "post",
        "incidents": "get",
        "workspaces": "get",
        "ask": "post",
        "delivery/preview": "post",
        "delivery/send": "post",
        "demo/{scenario}": "post",
        "validate": "post",
        "scan/database": "post",
        "incidents/{start}/{alert_id}/replay": "get",
        "feedback": "post",
        "tickets/draft": "post",
    }
    assert set(routes) == {"/api/" + p for p in public | protected.keys()}
    for path, method in protected.items():
        route = "/api/" + path
        operation = routes[route][method]
        assert operation["security"] and "4XX" in operation["responses"]
        result = api.request(
            method,
            route.replace("{alert_id}", "upi"),
            headers={"Authorization": "Bearer bad"},
        )
        assert (
            result.status_code == 401
            and result.json()["error"]["code"] == "UNAUTHORIZED"
        )


def test_browser_preflight(api):
    headers = {
        "Origin": "http://localhost:5173",
        "Access-Control-Request-Method": "POST",
        "Access-Control-Request-Headers": "authorization,content-type",
    }
    allowed = api.options("/api/scan", headers=headers)
    assert allowed.headers["Access-Control-Allow-Origin"] == headers["Origin"]
    denied = api.options(
        "/api/scan", headers={**headers, "Origin": "https://other.example"}
    )
    assert denied.status_code == 400 and denied.json()["error"]["code"] == "CORS_DENIED"
    assert "Access-Control-Allow-Origin" not in denied.headers


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        (b"Maharashtra", b"MH"),
        (b"iPhone", b"person@example.com"),
        (b"2026-11-11", b"2026-11-31"),
        (b",142,129,", b",142,143,"),
        (b",142,129,", b",142.3,129,"),
        (b",90880", b",-1"),
        (b",90880", b"nan"),
        (b",90880", b",NaN"),
        (b",90880", b",90880,secret"),
    ],
)
def test_invalid_aggregates_stop_before_engine(guest, original, replacement):
    result = upload(guest, CSV.replace(original, replacement, 1))
    assert result.status_code == 422
    assert result.json()["error"]["code"] == "VALIDATION_ERROR"
    assert replacement.decode() not in result.text
    assert not guest.app.state.engine.calls


def test_empty_scan_clears_alerts_preserves_feedback(guest):
    upload(guest)
    vote(guest)
    guest.app.state.engine.items = []
    assert upload(guest).json()["alerts"] == []
    data = guest.get("/api/alerts").json()
    assert data["alerts"] == [] and data["excluded_dates"] == DATES
    assert guest.get("/api/replay/upi").status_code == 404


def test_privacy_checks_nested_metadata(guest):
    upload(guest)
    vote(guest)
    assert guest.get("/api/privacy/status").status_code == 200
    with closing(sqlite3.connect(guest.app.state.db_path)) as conn, conn:
        conn.execute(
            "UPDATE alerts SET summary=json_set(summary,'$.customer_email','unexpected@example.com')"
        )
    result = guest.get("/api/privacy/status")
    assert result.status_code == 503
    assert result.json()["error"]["code"] == "PRIVACY_CHECK_FAILED"
    assert "unexpected@example.com" not in result.text


@pytest.mark.parametrize(
    "invalid", ["projection", "savings", "range", "contact", "drop"]
)
def test_inconsistent_engine_payload_never_replaces_feed(guest, invalid, monkeypatch):
    upload(guest)
    engine = guest.app.state.engine
    original = engine.build_replay_frames

    def replay(df, identifier):
        result = original(df, identifier)
        if invalid == "projection":
            result["days"][3]["is_projected"] = False
        if invalid == "savings":
            result["saved_pct"] = 99
        return result

    monkeypatch.setattr(engine, "build_replay_frames", replay)
    if invalid == "range":
        engine.items[0]["est_loss_min_inr"] = 160000
    if invalid == "contact":
        engine.items[0]["slice"] = "customer@example.com"
    if invalid == "drop":
        engine.items[0]["drop_pct"] = -44
    assert upload(guest).status_code == 502
    assert guest.get("/api/replay/upi").json()["saved_pct"] == 86
    assert guest.get("/api/privacy/status").status_code == 200


@pytest.mark.parametrize(
    "case", ["connection_lost", "rate_limit", "malformed", "truncated", "ok"]
)
def test_groq_request_and_fallback(guest, monkeypatch, case):
    calls = []

    async def send(self, request, **kwargs):
        calls.append(json.loads(request.content))
        if case == "connection_lost":
            raise httpx.ConnectError("Offline", request=request)
        payload = {
            "choices": [{"message": {"content": "Review gateway failures by device."}}]
        }
        if case == "truncated":
            payload["choices"][0]["finish_reason"] = "length"
        return httpx.Response(
            429 if case == "rate_limit" else 200,
            request=request,
            json={} if case == "malformed" else payload,
        )

    monkeypatch.setenv("GROQ_API_KEY", "test-only")
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    monkeypatch.setattr(httpx.AsyncClient, "send", send)
    upload(guest)
    start = time.monotonic()
    result = guest.post("/api/tickets/draft", json={"alert_id": "upi"}).json()
    assert time.monotonic() - start < 3
    assert len(calls) == 1
    assert calls[0]["model"] == "openai/gpt-oss-20b"
    assert calls[0]["include_reasoning"] is False
    fields = json.loads(calls[0]["messages"][1]["content"])
    assert set(fields) == {"slice", "severity", "release_hint"}
    assert result["source"] == ("groq" if case == "ok" else "python_fallback")
    assert "₹40,000" in result["body"] and result["latency_ms"] < 3000
