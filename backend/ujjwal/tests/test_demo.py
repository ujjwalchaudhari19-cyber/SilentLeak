"""Gate the actual backend integration separately from isolated API tests."""

import importlib
from io import BytesIO

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ..main import create_app
from .conftest import CSV, DATES, upload, vote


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


def test_shared_engine_round_trip(tmp_path, monkeypatch):
    # Run automatically once the shared package exists. An incomplete implementation
    # should fail the test instead of silently routing requests to the fixture.
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    app = create_app(tmp_path)
    engine = importlib.import_module(app.state.engine_module)
    if not any(
        hasattr(engine, name)
        for name in ("validate_and_load", "run_scan", "build_replay_frames")
    ):
        pytest.skip("Shared scan engine has no contract exports yet")
    with TestClient(app) as client:
        session = client.post("/api/auth/guest", json={}).json()
        client.headers["Authorization"] = "Bearer " + session["access_token"]
        result = upload(client)
        assert result.status_code == 200, result.text
        (alert,) = result.json()["alerts"]
        assert alert["slice"] == "UPI × iPhone × Maharashtra"
        assert alert["leak_dates"] == DATES
        assert alert["release_hint"] == "App v4.2"
        assert alert["daily_loss_inr"] == pytest.approx(40000, rel=0.05)
        key = alert["alert_id"]
        replay = client.get(f"/api/replay/{key}").json()
        assert replay["saved_inr"] == pytest.approx(18 * alert["daily_loss_inr"])
        assert vote(client, key).json()["excluded_dates"] == DATES
        assert (
            client.post("/api/tickets/draft", json={"alert_id": key}).json()["source"]
            == "python_fallback"
        )
        assert (
            client.get("/api/privacy/status").json()["zero_raw_data_retained"] is True
        )
