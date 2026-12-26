"""Gate the actual backend integration separately from isolated API tests."""

from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ..main import create_app
from .conftest import CSV, DATES, upload, vote

ENGINE_DEMO = (
    Path(__file__).resolve().parents[2] / "shreeyash" / "engine" / "demo_data.csv"
)


def test_demo_is_a_localized_leak_with_normal_store_totals():
    rows = pd.read_csv(BytesIO(CSV), dtype={"app_version": str})
    affected = rows[
        (rows.payment_method == "UPI")
        & (rows.device == "iPhone")
        & (rows.state == "Maharashtra")
    ]
    assert len(affected) == 31 and affected.date.is_unique
    assert list(affected.date.tail(3)) == DATES
    assert affected.attempts.eq(142).all()
    assert affected.attempted_amount_inr.eq(142 * 640).all()
    assert affected.app_version.tolist() == ["4.1"] * 28 + ["4.2"] * 3
    rate = 100 * affected.successes / affected.attempts
    assert rate.round().tolist() == [91] * 28 + [47] * 3
    sales = rows.attempted_amount_inr * rows.successes / rows.attempts
    assert sales.groupby(rows.date).sum().between(950000, 1050000).all()


@pytest.fixture
def live_engine(tmp_path, monkeypatch):
    monkeypatch.delenv("SILENTLEAK_ENGINE", raising=False)
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = create_app(tmp_path)
    assert app.state.engine_module == "backend.shreeyash.engine"
    with TestClient(app) as client:
        session = client.post("/api/auth/guest", json={}).json()
        client.headers["Authorization"] = "Bearer " + session["access_token"]
        yield client


@pytest.mark.parametrize("source", ["api", "engine"])
def test_shared_engine_round_trip(live_engine, source):
    client = live_engine
    result = upload(client, CSV if source == "api" else ENGINE_DEMO.read_bytes())
    assert result.status_code == 200, result.text
    (alert,) = result.json()["alerts"]
    assert alert["slice"] == "UPI × iPhone × Maharashtra"
    assert alert["leak_dates"] == DATES
    assert alert["release_hint"] == "App v4.2"
    assert alert["daily_loss_inr"] == pytest.approx(40000, rel=0.05)
    key = alert["alert_id"]
    assert key == "alt_upi_iphone_maharashtra"
    assert alert["severity"] == "P1"
    assert alert["daily_loss_inr"] == 39680
    assert alert["adtributor_tree"][-1]["status"] == "root_cause"
    assert client.get("/api/alerts").json()["alerts"] == [alert]
    replay = client.get(f"/api/replay/{key}").json()
    assert replay["saved_inr"] == pytest.approx(18 * alert["daily_loss_inr"])
    assert vote(client, key).json()["excluded_dates"] == DATES
    assert (
        client.post("/api/tickets/draft", json={"alert_id": key}).json()["source"]
        == "python_fallback"
    )
    assert client.get("/api/privacy/status").json()["zero_raw_data_retained"] is True


def test_deduplicated_upload(live_engine):
    raw = ENGINE_DEMO.read_bytes()
    result = upload(live_engine, raw.rstrip() + b"\n" + raw.splitlines()[1] + b"\n")
    assert result.status_code == 200, result.text
    assert result.json()["validation"]["row_count"] == len(raw.splitlines()) - 1


def test_masked_history_and_confirmed_window(live_engine):
    # Two weaker comparison days change the median unless one is excluded.
    data = ENGINE_DEMO.read_bytes()
    for day in (b"2026-11-11", b"2026-11-18"):
        prefix = day + b",UPI,iPhone,Maharashtra,4.1,142,"
        data = data.replace(prefix + b"129,", prefix + b"100,")
    initial = upload(live_engine, data).json()["alerts"][0]
    key = initial["alert_id"]
    assert vote(live_engine, key).json()["excluded_dates"] == DATES
    result = upload(live_engine, data, dates='["2026-11-11"]')
    assert result.status_code == 200, result.text
    (alert,) = result.json()["alerts"]
    assert alert["status"] == "confirmed_leak"
    assert alert["daily_loss_inr"] == 39680 > initial["daily_loss_inr"]
    assert live_engine.get(f"/api/replay/{key}").json()["saved_inr"] == 18 * 39680


def test_history_recovery_and_isolation(live_engine):
    client = live_engine

    def simulate(name):
        return client.post("/api/demo/" + name)

    def history():
        return client.get("/api/incidents").json()

    a = simulate("release").json()["alerts"][0]
    key = dict(alert_id=a["alert_id"], start=a["leak_dates"][0])
    assert client.post(
        "/api/incidents", json={**key, "action": "investigate"}
    ).is_success
    monitor = {**key, "action": "monitor", "fixed_on": a["leak_dates"][-1]}
    assert client.post("/api/incidents", json=monitor).status_code == 409
    assert vote(client, a["alert_id"]).is_success
    assert client.post("/api/incidents", json=monitor).is_success
    assert simulate("release").is_success
    assert history()[0]["progress"]["recovery"] == "insufficient"
    assert simulate("invalid").status_code == 422
    assert simulate("recovery").json()["alerts"] == []
    assert history()[0]["progress"]["stage"] == "resolved"
    assert not history()[0]["current"]
    assert simulate("recurrence").is_success
    assert history()[-1]["progress"]["recovery"] == "regressed"
    assert client.get("/api/privacy/status").is_success
    token = client.post("/api/auth/guest", json={}).json()["access_token"]
    client.headers["Authorization"] = "Bearer " + token
    assert history() == []
    assert client.post("/api/incidents", json=monitor).status_code == 404


def test_quality_preserves_feed(live_engine):
    from ..demo import fixture

    r = live_engine.post(
        "/api/validate", files={"file": ("test.csv", fixture("duplicate"), "text/csv")}
    )
    assert r.json()["duplicates"] == 1
    assert live_engine.get("/api/incidents").json() == []


def test_legacy_schema_upgrade(tmp_path):
    from .. import db
    from contextlib import closing
    import sqlite3

    path = tmp_path / "previous.db"
    with closing(sqlite3.connect(path)) as conn, conn:
        conn.execute(db.LEGACY)
        conn.execute(
            "INSERT INTO alerts VALUES(?,?,?,?,?)",
            (
                "owner",
                "id",
                "scan",
                '{"leak_dates":["2026-10-10"],"status":"confirmed_leak"}',
                "{}",
            ),
        )
    db.initialize(path)
    db.initialize(path)
    with closing(sqlite3.connect(path)) as conn:
        assert conn.execute(
            "SELECT start_date,current,json_extract(progress,'$.stage') FROM alerts"
        ).fetchone() == ("2026-10-10", 1, "confirmed")


def test_archived_review(live_engine):
    a = live_engine.post("/api/demo/release").json()["alerts"][0]
    assert live_engine.post("/api/demo/healthy").is_success
    response = live_engine.post(
        "/api/feedback",
        params={"start": a["leak_dates"][0]},
        json={"alert_id": a["alert_id"], "verdict": "real_leak"},
    )
    assert response.json()["alerts"] == []
    assert (
        live_engine.get("/api/incidents").json()[0]["progress"]["stage"] == "confirmed"
    )


def test_simulated_worker(live_engine):
    from ..worker import once

    assert once(live_engine, demo=True) == 1
