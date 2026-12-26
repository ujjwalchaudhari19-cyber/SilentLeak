"""Unit tests for Phase 3 continuous monitoring primitives."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.ujjwal.monitoring import (
    AlertThresholds,
    ExecutionLog,
    ScanExecutionRecord,
    build_alert_notification,
    build_recovery_notification,
    check_database_health,
    dispatch_notifications,
    filter_actionable_alerts,
    has_new_data,
    next_run_iso,
    resolve_interval_seconds,
    retry_with_backoff,
)


def _sample_alert(
    alert_id: str = "alt_upi_iphone_maharashtra",
    severity: str = "P1",
    daily_loss_inr: float = 40000,
    confidence: int = 92,
) -> dict:
    return {
        "alert_id": alert_id,
        "severity": severity,
        "slice": "UPI × iPhone × Maharashtra",
        "leak_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
        "success_rate_before": 91.0,
        "success_rate_after": 47.0,
        "daily_loss_inr": daily_loss_inr,
        "release_hint": "App v4.2",
        "intelligence": {"confidence": {"score": confidence, "label": "high"}},
    }


def test_schedule_presets_and_next_run():
    assert resolve_interval_seconds("hourly") == 3600
    assert resolve_interval_seconds("daily") == 86400
    assert resolve_interval_seconds("weekly") == 604800
    assert resolve_interval_seconds(hours=6) == 21600
    with pytest.raises(ValueError):
        resolve_interval_seconds(hours=0)
    base = datetime(2026, 12, 26, 12, 0, tzinfo=timezone.utc)
    assert next_run_iso(3600, base) == "2026-12-26T13:00:00+00:00"


def test_thresholds_filter_alerts(monkeypatch):
    monkeypatch.setenv("SL_MIN_DAILY_LOSS_INR", "20000")
    monkeypatch.setenv("SL_MIN_CONFIDENCE_SCORE", "80")
    monkeypatch.setenv("SL_MIN_SEVERITY", "P2")
    monkeypatch.setenv("SL_NOTIFY_ON_RECOVERY", "true")
    thresholds = AlertThresholds.from_env()

    alerts = [
        _sample_alert("alt_a", "P1", 40000, 92),  # qualifies
        _sample_alert("alt_b", "P3", 45000, 95),  # filtered by severity
        _sample_alert("alt_c", "P1", 10000, 95),  # filtered by loss
        _sample_alert("alt_d", "P1", 35000, 50),  # filtered by confidence
    ]
    qualified = filter_actionable_alerts(alerts, thresholds)
    assert [a["alert_id"] for a in qualified] == ["alt_a"]


def test_has_new_data_watermark():
    assert has_new_data(None, "2026-12-25") is True
    assert has_new_data("2026-12-24", "2026-12-25") is True
    assert has_new_data("2026-12-25", "2026-12-25") is False
    assert has_new_data("2026-12-26", "2026-12-25") is False
    assert has_new_data("2026-12-25", None) is False


def test_retry_with_backoff_transient_and_non_retryable():
    sleeps: list[float] = []
    calls = 0

    def flaky():
        nonlocal calls
        calls += 1
        if calls < 3:
            raise TimeoutError("transient")
        return "ok"

    result, attempts = retry_with_backoff(flaky, max_attempts=3, base_delay_seconds=2.0, sleep_fn=sleeps.append)
    assert result == "ok"
    assert attempts == 3
    assert sleeps == [2.0, 4.0]

    fail_calls = 0

    def bad_input():
        nonlocal fail_calls
        fail_calls += 1
        raise ValueError("not retryable")

    with pytest.raises(ValueError):
        retry_with_backoff(bad_input, max_attempts=3, sleep_fn=sleeps.append)
    assert fail_calls == 1


def test_execution_log_ring_buffer():
    log = ExecutionLog(maxlen=2)
    for i in range(3):
        log.record(
            ScanExecutionRecord(
                run_id=f"run_{i}",
                status="succeeded",
                started_at="2026-12-26T00:00:00+00:00",
                finished_at="2026-12-26T00:00:01+00:00",
                duration_ms=1000,
                alerts_detected=i,
            )
        )
    recent = log.list_recent()
    assert [r["run_id"] for r in recent] == ["run_2", "run_1"]
    assert log.latest() is not None and log.latest().run_id == "run_2"


def test_database_health_probe_redacts_errors(monkeypatch):
    import sys
    import types

    secret_dsn = "postgresql://admin:supersecret@db.internal:5432/prod"

    class FakeCursor:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def execute(self, sql):
            assert sql == "SELECT 1"

        def fetchone(self):
            return (1,)

    class FakeConn:
        def set_session(self, **kwargs):
            assert kwargs.get("readonly") is True

        def cursor(self):
            return FakeCursor()

        def close(self):
            pass

    fake_pg = types.SimpleNamespace(connect=lambda dsn, connect_timeout: FakeConn())
    monkeypatch.setitem(sys.modules, "psycopg2", fake_pg)
    ok = check_database_health(secret_dsn)
    assert ok["healthy"] is True
    assert ok["read_only"] is True
    assert ok["error_type"] is None

    def fail_connect(dsn, connect_timeout):
        raise RuntimeError(f"failed for {secret_dsn}")

    monkeypatch.setitem(sys.modules, "psycopg2", types.SimpleNamespace(connect=fail_connect))
    bad = check_database_health(secret_dsn)
    assert bad["healthy"] is False
    assert bad["error_type"] == "RuntimeError"
    assert "supersecret" not in str(bad)
    assert "db.internal" not in str(bad)


def test_dispatch_alert_and_recovery_notifications():
    sent: list[tuple[str, str, str, str]] = []

    def fake_send(channel, target, title, body):
        sent.append((channel, target, title, body))

    prev = [_sample_alert("alt_old", "P1", 30000, 90)]
    curr = [_sample_alert("alt_new", "P1", 40000, 92)]
    summary = dispatch_notifications(
        alerts=curr,
        thresholds=AlertThresholds(min_daily_loss_inr=10000, min_confidence_score=70, min_severity="P2"),
        channels={"slack": "#alerts", "email": "ops@example.com"},
        previous_alerts=prev,
        sender=fake_send,
    )
    assert summary["alerts_notified"] == 2
    assert summary["recoveries_notified"] == 2
    assert summary["failures"] == 0
    assert any("[RECOVERED]" in item[2] for item in sent)
    assert any("[P1] SilentLeak alert" in item[2] for item in sent)

    t, b = build_alert_notification(curr[0])
    assert "UPI × iPhone × Maharashtra" in t
    assert "92/100" in b
    rt, rb = build_recovery_notification(prev[0])
    assert "[RECOVERED]" in rt
    assert "₹30,000" in rb
