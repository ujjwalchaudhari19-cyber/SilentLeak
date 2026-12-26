import asyncio
import sqlite3
import time
from contextlib import closing

import pytest

from .. import ticket_generator
from .conftest import CSV, DATES, alert, upload, vote


def test_auth(api):
    body = {"email": "owner@example.com", "password": "password42"}
    assert api.post("/api/auth/register", json=body).status_code == 201
    assert api.post("/api/auth/register", json=body).status_code == 409
    assert (
        api.post("/api/auth/login", json={**body, "password": "bad"}).status_code == 401
    )
    result = api.post("/api/auth/login", json=body).json()
    assert result["mode"] == "user" and result["email"] == body["email"]
    api.headers["Authorization"] = "Bearer " + result["access_token"]
    assert upload(api).status_code == 200
    api.headers["Authorization"] = (
        "Bearer " + api.post("/api/auth/login", json=body).json()["access_token"]
    )
    assert api.get("/api/alerts").json()["alerts"][0]["alert_id"] == "upi"
    raw = api.app.state.db_path.read_bytes()
    assert all(s not in raw for s in (b"owner@example.com", b"password42", b"90880"))


def test_errors(api):
    for r in (
        api.get("/api/alerts"),
        api.post("/api/upload"),
        api.post("/api/auth/register", json={"password": "hidden"}),
    ):
        assert r.status_code in (401, 404, 422)
        assert set(r.json()["error"]) == {"code", "message", "details"}
        assert "hidden" not in r.text


def test_scan_feedback_replay(guest):
    result = upload(guest, dates='["2026-11-01"]').json()
    assert result["validation"] == {
        "valid": True,
        "pii_detected": False,
        "row_count": 248,
        "stripped_columns": [],
    }
    assert guest.app.state.engine.calls == [
        ([], ["2026-11-01"], [{"app_version": "4.2", "release_date": DATES[0]}])
    ]
    assert result["alerts"][0]["rank"] == 1
    replay = guest.get("/api/replay/upi").json()
    assert replay["saved_inr"] == 720000 and len(replay["days"]) == 21
    assert [d["is_projected"] for d in replay["days"]] == [False] * 3 + [True] * 18
    for _ in range(2):
        feedback = vote(guest).json()
        assert feedback["excluded_dates"] == DATES
        assert feedback["alerts"][0]["status"] == "confirmed_leak"
        assert feedback["ranking_mode"] == "rupee_loss"
    assert upload(guest).status_code == 200
    assert guest.app.state.engine.calls[-1][0] == DATES
    assert vote(guest, verdict="false_alarm").json()["excluded_dates"] == []
    assert guest.get("/api/alerts").json()["alerts"][0]["status"] == "false_alarm"


def test_guest_isolation(guest):
    upload(guest)
    vote(guest)
    guest.headers["Authorization"] = (
        "Bearer " + guest.post("/api/auth/guest").json()["access_token"]
    )
    assert guest.get("/api/alerts").json() == {
        "alerts": [],
        "excluded_dates": [],
        "zero_raw_data_retained": True,
    }
    assert guest.get("/api/replay/upi").status_code == 404
    assert vote(guest).status_code == 404
    assert guest.post("/api/tickets/draft", json={"alert_id": "upi"}).status_code == 404


def test_bad_scan_preserves_feed(guest):
    upload(guest)
    assert upload(guest, dates='["2026-02-30"]').status_code == 422
    r = upload(guest, b"email," + CSV)
    assert r.status_code == 422 and r.json()["error"]["details"]["pii_detected"]
    guest.app.state.engine.items[0]["customer_id"] = "must-not-persist"
    assert upload(guest).status_code == 502
    assert len(guest.get("/api/alerts").json()["alerts"]) == 1
    assert b"must-not-persist" not in guest.app.state.db_path.read_bytes()
    guest.app.state.engine = None
    guest.app.state.engine_module = "missing_engine"
    assert upload(guest).status_code == 503


def test_empty_engine_package(guest):
    guest.app.state.engine = None
    guest.app.state.engine_module = (
        "json"  # Importable, but missing all three engine exports.
    )
    response = upload(guest)
    assert response.status_code == 503
    assert response.json()["error"]["code"] == "ENGINE_UNAVAILABLE"


def test_privacy(guest):
    result = guest.get("/api/privacy/status").json()
    assert result == {
        "zero_raw_data_retained": True,
        "raw_order_rows": 0,
        "pii_columns_stored": 0,
        "stored_tables": ["users", "alerts", "feedback_weights", "leak_date_masks"],
    }
    with closing(sqlite3.connect(guest.app.state.db_path)) as c:
        c.execute("CREATE TABLE unexpected(order_id TEXT)")
    assert guest.get("/api/privacy/status").status_code == 503


def test_ranking_and_overlapping_masks(guest):
    guest.app.state.engine.items = [
        alert(f"{m}{i}", 40500 if m == "Card" else 40000, m)
        for m in ("UPI", "Card")
        for i in range(6)
    ]
    assert upload(guest).json()["alerts"][0]["alert_id"] == "Card0"
    for i in range(5):
        assert vote(guest, f"UPI{i}").json()["ranking_mode"] == "rupee_loss"
        result = vote(guest, f"Card{i}", "false_alarm").json()
        assert result["ranking_mode"] == ("scikit_learn" if i == 4 else "rupee_loss")
    ids = [a["alert_id"] for a in result["alerts"]]
    assert ids.index("UPI5") < ids.index("Card5")
    assert vote(guest, "UPI1", "false_alarm").json()["excluded_dates"] == DATES


@pytest.mark.parametrize("case", ["offline", "timeout", "bad", "success"])
def test_ticket(guest, monkeypatch, case):
    async def provider(*args):
        if case == "timeout":
            await asyncio.sleep(6)
        return (
            "Compare gateway responses." if case == "success" else "Estimated loss ₹999"
        )

    if case != "offline":
        monkeypatch.setenv("GROQ_API_KEY", "test")
        monkeypatch.setenv("GROQ_MODEL", "test")
        monkeypatch.setattr(ticket_generator, "groq_note", provider)
    upload(guest)
    start = time.monotonic()
    result = guest.post("/api/tickets/draft", json={"alert_id": "upi"}).json()
    assert time.monotonic() - start < 3
    assert result["source"] == ("groq" if case == "success" else "python_fallback")
    assert result["est_loss"] == "₹1.0L–₹1.4L" and "999" not in result["body"]
    assert 0 <= result["latency_ms"] < 3000
    if case == "timeout":
        assert result["latency_ms"] >= 2200
