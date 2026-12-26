"""Opt-in operator process. Never pass credentials on the command line."""

import argparse
import os
import time
from datetime import date, datetime, timedelta, timezone

import httpx

from backend.shreeyash.engine.ingestion import fetch_postgres_aggregates

from .monitoring import (
    AlertThresholds,
    MonitorState,
    ScanExecutionRecord,
    check_database_health,
    dispatch_notifications,
    has_new_data,
    make_run_id,
    next_run_iso,
    resolve_interval_seconds,
    retry_with_backoff,
)


def _configured_channels() -> dict[str, str]:
    channels: dict[str, str] = {}
    if os.getenv("SL_SLACK_CHANNEL") and os.getenv("SL_SLACK_WEBHOOK"):
        channels["slack"] = os.environ["SL_SLACK_CHANNEL"]
    if all(
        os.getenv("SL_" + k)
        for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_TO")
    ):
        channels["email"] = os.environ["SL_EMAIL_TO"]
    return channels


def collect(dsn, end):
    frame, report = fetch_postgres_aggregates(
        dsn, (end - timedelta(days=62)).isoformat(), end.isoformat()
    )
    if (
        not report["valid"]
        or report["errors"]
        or report["pii_detected"]
        or report["stripped_columns"]
        or frame.empty
        or str(frame.date.max()) != end.isoformat()
    ):
        raise ValueError("Missing or invalid daily aggregates")
    return frame.to_csv(index=False).encode()


def once(client, demo=False, return_alerts=False):
    if demo:
        auth = client.post("/api/auth/guest", json={})
    elif os.getenv("SILENTLEAK_FIREBASE_API_KEY"):
        auth = client.post(
            "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword",
            params={"key": os.environ["SILENTLEAK_FIREBASE_API_KEY"]},
            json={
                "email": os.environ["SILENTLEAK_SCAN_EMAIL"],
                "password": os.environ["SILENTLEAK_SCAN_PASSWORD"],
                "returnSecureToken": True,
            },
        )
    else:
        auth = client.post(
            "/api/auth/login",
            json={
                "email": os.environ["SILENTLEAK_SCAN_EMAIL"],
                "password": os.environ["SILENTLEAK_SCAN_PASSWORD"],
            },
        )
    session = auth.raise_for_status().json()
    token = session["idToken"] if "idToken" in session else session["access_token"]
    headers = {"Authorization": "Bearer " + token}
    if demo:
        response = client.post("/api/demo/release", headers=headers)
    else:
        raw = collect(
            os.environ["SILENTLEAK_STORE_DSN"], date.today() - timedelta(days=1)
        )
        files = {"file": ("store.csv", raw, "text/csv")}
        quality = (
            client.post("/api/validate", files=files, headers=headers)
            .raise_for_status()
            .json()
        )
        if not quality["consecutive"] or quality["days"] < 31:
            raise ValueError("Insufficient coverage")
        response = client.post("/api/scan", files=files, headers=headers)
    alerts = response.raise_for_status().json()["alerts"]
    if return_alerts:
        return alerts
    return len(alerts)


def main():
    parser = argparse.ArgumentParser(
        description="Scan yesterday's payment aggregates using a local API."
    )
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--hours", type=int, choices=range(1, 169), metavar="1..168")
    parser.add_argument("--schedule", choices=("hourly", "daily", "weekly"))
    parser.add_argument("--notify", action="store_true")
    parser.add_argument("--check-db-health", action="store_true")
    options = parser.parse_args()

    if options.check_db_health:
        dsn = os.environ["SILENTLEAK_STORE_DSN"]
        health = check_database_health(dsn)
        print(
            f"DB health: healthy={health['healthy']} latency_ms={health['latency_ms']} "
            f"error={health['error_type']}",
            flush=True,
        )
        if not health["healthy"]:
            raise SystemExit(1)
        return

    continuous = options.hours is not None or options.schedule is not None
    interval_seconds = resolve_interval_seconds(options.schedule, options.hours)
    thresholds = AlertThresholds.from_env()
    channels = _configured_channels() if options.notify else {}
    state = MonitorState()

    with httpx.Client(
        base_url=f"http://127.0.0.1:{options.port}", timeout=120, trust_env=False
    ) as client:
        while True:
            run_id = make_run_id()
            started_dt = datetime.now(timezone.utc)
            t0 = time.perf_counter()
            target_end = (date.today() - timedelta(days=1)).isoformat()

            if continuous and not options.demo and not has_new_data(state.last_scanned_date, target_end):
                finished_dt = datetime.now(timezone.utc)
                state.execution_log.record(
                    ScanExecutionRecord(
                        run_id=run_id,
                        status="skipped_no_new_data",
                        started_at=started_dt.isoformat(),
                        finished_at=finished_dt.isoformat(),
                        duration_ms=int(round((time.perf_counter() - t0) * 1000.0)),
                        data_end_date=target_end,
                    )
                )
                print(
                    f"[{run_id}] Skipped (no new data after {state.last_scanned_date}); "
                    f"next={next_run_iso(interval_seconds, finished_dt)}",
                    flush=True,
                )
                time.sleep(interval_seconds)
                continue

            try:
                alerts, attempts = retry_with_backoff(
                    lambda: once(client, options.demo, return_alerts=True),
                    max_attempts=3,
                    base_delay_seconds=5.0,
                )
                notify_summary = {"alerts_notified": 0, "recoveries_notified": 0}
                if channels:
                    notify_summary = dispatch_notifications(
                        alerts=alerts,
                        thresholds=thresholds,
                        channels=channels,
                        previous_alerts=state.last_alerts,
                    )
                state.last_alerts = alerts
                state.last_scanned_date = target_end
                finished_dt = datetime.now(timezone.utc)
                state.execution_log.record(
                    ScanExecutionRecord(
                        run_id=run_id,
                        status="succeeded",
                        started_at=started_dt.isoformat(),
                        finished_at=finished_dt.isoformat(),
                        duration_ms=int(round((time.perf_counter() - t0) * 1000.0)),
                        attempts=attempts,
                        alerts_detected=len(alerts),
                        alerts_notified=notify_summary["alerts_notified"],
                        recoveries_notified=notify_summary["recoveries_notified"],
                        data_end_date=target_end,
                    )
                )
                print(
                    f"[{run_id}] Scan completed - {len(alerts)} alerts "
                    f"(notified={notify_summary['alerts_notified']}, "
                    f"recoveries={notify_summary['recoveries_notified']})",
                    flush=True,
                )
            except Exception as exc:  # noqa: BLE001 - worker boundary redacts provider errors
                finished_dt = datetime.now(timezone.utc)
                state.execution_log.record(
                    ScanExecutionRecord(
                        run_id=run_id,
                        status="failed",
                        started_at=started_dt.isoformat(),
                        finished_at=finished_dt.isoformat(),
                        duration_ms=int(round((time.perf_counter() - t0) * 1000.0)),
                        error_type=type(exc).__name__,
                    )
                )
                # Avoid leaking credentials, CSV values or database hostnames into logs.
                print(f"[{run_id}] Scan failed ({type(exc).__name__})", flush=True)
                if not continuous:
                    raise SystemExit(1) from None

            if not continuous:
                return
            time.sleep(interval_seconds)


if __name__ == "__main__":
    main()
