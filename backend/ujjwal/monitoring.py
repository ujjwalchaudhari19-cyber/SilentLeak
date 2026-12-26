"""Continuous monitoring primitives for SilentLeak (Phase 3).

Keeps zero raw transaction data and zero credentials in logs or state:
- Schedule presets (hourly / daily / weekly) and next-run calculation
- Configurable alert thresholds (loss, confidence, severity, recovery)
- Exponential backoff retries (transient vs non-retryable errors)
- Read-only PostgreSQL connection health probe
- Watermark check for newly available aggregate dates
- Redacted in-memory scan execution logs (bounded ring buffer)
- Automatic alert and recovery notification builders & dispatcher
"""

from __future__ import annotations

import os
import time
from collections import deque
from contextlib import closing
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Callable, Literal, TypeVar
from uuid import uuid4

import httpx

ScheduleName = Literal["hourly", "daily", "weekly"]
SeverityName = Literal["P1", "P2", "P3"]

SCHEDULE_SECONDS: dict[str, int] = {
    "hourly": 3600,
    "daily": 86400,
    "weekly": 604800,
}

SEVERITY_RANK: dict[str, int] = {
    "P1": 3,
    "P2": 2,
    "P3": 1,
}

T = TypeVar("T")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def resolve_interval_seconds(
    schedule: ScheduleName | None = None,
    hours: int | None = None,
) -> int:
    """Resolve a monitoring interval from a preset name or explicit hour count."""
    if hours is not None:
        if hours < 1 or hours > 168:
            raise ValueError("hours must be between 1 and 168")
        return hours * 3600
    if schedule is not None:
        if schedule not in SCHEDULE_SECONDS:
            raise ValueError(f"Unsupported schedule: {schedule}")
        return SCHEDULE_SECONDS[schedule]
    return SCHEDULE_SECONDS["daily"]


def next_run_iso(interval_seconds: int, from_time: datetime | None = None) -> str:
    """Return ISO-8601 UTC timestamp for the next scheduled scan."""
    base = from_time or _utc_now()
    return (base + timedelta(seconds=max(1, interval_seconds))).isoformat()


@dataclass(frozen=True)
class AlertThresholds:
    """Configurable notification gates for automated monitoring."""

    min_daily_loss_inr: float = 0.0
    min_confidence_score: int = 0
    min_severity: SeverityName = "P3"
    notify_on_recovery: bool = True

    @classmethod
    def from_env(cls) -> AlertThresholds:
        min_loss = float(os.getenv("SL_MIN_DAILY_LOSS_INR", "0") or "0")
        min_conf = int(os.getenv("SL_MIN_CONFIDENCE_SCORE", "0") or "0")
        raw_sev = (os.getenv("SL_MIN_SEVERITY", "P3") or "P3").upper()
        min_sev: SeverityName = raw_sev if raw_sev in SEVERITY_RANK else "P3"  # type: ignore[assignment]
        notify_rec = os.getenv("SL_NOTIFY_ON_RECOVERY", "true").strip().lower() not in {
            "0",
            "false",
            "no",
            "off",
        }
        return cls(
            min_daily_loss_inr=max(0.0, min_loss),
            min_confidence_score=max(0, min(100, min_conf)),
            min_severity=min_sev,
            notify_on_recovery=notify_rec,
        )

    def qualifies(self, alert: dict[str, Any]) -> bool:
        """Return True if an alert dict satisfies all configured thresholds."""
        loss = float(alert.get("daily_loss_inr", 0.0))
        if loss < self.min_daily_loss_inr:
            return False
        sev = str(alert.get("severity", "P3")).upper()
        if SEVERITY_RANK.get(sev, 0) < SEVERITY_RANK.get(self.min_severity, 1):
            return False
        intel = alert.get("intelligence") or {}
        conf = intel.get("confidence") if isinstance(intel, dict) else None
        if isinstance(conf, dict) and int(conf.get("score", 0)) < self.min_confidence_score:
            return False
        return True


def filter_actionable_alerts(
    alerts: list[dict[str, Any]],
    thresholds: AlertThresholds,
) -> list[dict[str, Any]]:
    """Filter alerts that meet the configured notification thresholds."""
    return [a for a in alerts if thresholds.qualifies(a)]


def has_new_data(last_scanned_date: str | None, available_end_date: str | None) -> bool:
    """Return True when the source exposes a date newer than the last completed scan."""
    if not available_end_date:
        return False
    if not last_scanned_date:
        return True
    return str(available_end_date)[:10] > str(last_scanned_date)[:10]


@dataclass
class ScanExecutionRecord:
    """Privacy-safe metadata record for a single scheduled scan attempt."""

    run_id: str
    status: Literal["succeeded", "skipped_no_new_data", "failed"]
    started_at: str
    finished_at: str
    duration_ms: int
    attempts: int = 1
    alerts_detected: int = 0
    alerts_notified: int = 0
    recoveries_notified: int = 0
    data_end_date: str | None = None
    error_type: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class ExecutionLog:
    """Bounded in-memory execution log that never stores credentials or raw data."""

    def __init__(self, maxlen: int = 100) -> None:
        self._records: deque[ScanExecutionRecord] = deque(maxlen=max(1, maxlen))

    def record(self, entry: ScanExecutionRecord) -> ScanExecutionRecord:
        self._records.append(entry)
        return entry

    def latest(self) -> ScanExecutionRecord | None:
        return self._records[-1] if self._records else None

    def list_recent(self, limit: int = 20) -> list[dict[str, Any]]:
        items = list(self._records)[-max(1, limit) :]
        return [item.to_dict() for item in reversed(items)]


def retry_with_backoff(
    fn: Callable[[], T],
    max_attempts: int = 3,
    base_delay_seconds: float = 5.0,
    non_retryable: tuple[type[BaseException], ...] = (KeyError, ValueError, httpx.HTTPStatusError),
    sleep_fn: Callable[[float], None] = time.sleep,
) -> tuple[T, int]:
    """Execute `fn` with exponential backoff, returning `(result, attempt_count)`."""
    if max_attempts < 1:
        raise ValueError("max_attempts must be >= 1")
    last_exc: BaseException | None = None
    for attempt in range(1, max_attempts + 1):
        try:
            return fn(), attempt
        except Exception as exc:  # noqa: BLE001 - caller logs only type name
            last_exc = exc
            if isinstance(exc, non_retryable) or attempt == max_attempts:
                raise
            sleep_fn(base_delay_seconds * (2 ** (attempt - 1)))
    assert last_exc is not None
    raise last_exc


def check_database_health(dsn: str, timeout_seconds: int = 5) -> dict[str, Any]:
    """Run a read-only PostgreSQL connectivity probe without leaking DSN/credentials."""
    started = time.perf_counter()
    try:
        import psycopg2

        with closing(psycopg2.connect(dsn, connect_timeout=max(1, timeout_seconds))) as conn:
            conn.set_session(readonly=True, autocommit=True)
            with conn.cursor() as cur:
                cur.execute("SELECT 1")
                row = cur.fetchone()
        latency_ms = int(round((time.perf_counter() - started) * 1000.0))
        return {
            "healthy": bool(row and row[0] == 1),
            "read_only": True,
            "latency_ms": latency_ms,
            "checked_at": _utc_now().isoformat(),
            "error_type": None,
        }
    except Exception as exc:  # noqa: BLE001 - redact hostnames/credentials from probe errors
        latency_ms = int(round((time.perf_counter() - started) * 1000.0))
        return {
            "healthy": False,
            "read_only": True,
            "latency_ms": latency_ms,
            "checked_at": _utc_now().isoformat(),
            "error_type": type(exc).__name__,
        }


def build_alert_notification(alert: dict[str, Any]) -> tuple[str, str]:
    """Build grounded (title, body) text for an actionable leak alert."""
    severity = str(alert.get("severity", "P3"))
    slice_name = str(alert.get("slice", "Unknown segment"))
    leak_dates = list(alert.get("leak_dates") or [])
    window = f"{leak_dates[0]} to {leak_dates[-1]}" if len(leak_dates) >= 2 else "latest window"
    sr_before = float(alert.get("success_rate_before", 0.0))
    sr_after = float(alert.get("success_rate_after", 0.0))
    daily_loss = float(alert.get("daily_loss_inr", 0.0))
    release_hint = alert.get("release_hint") or "no match"

    intel = alert.get("intelligence") or {}
    conf = intel.get("confidence") if isinstance(intel, dict) else None
    conf_line = (
        f"Confidence: {conf.get('score')}/100 ({conf.get('label')})\n"
        if isinstance(conf, dict) and conf.get("score") is not None
        else ""
    )

    title = f"[{severity}] SilentLeak alert · {slice_name}"
    body = (
        f"Window: {window}\n"
        f"Success rate: {sr_before:g}% -> {sr_after:g}%\n"
        f"Estimated daily loss: ₹{daily_loss:,.0f}\n"
        f"{conf_line}"
        f"Release correlation: {release_hint}\n"
        "Review gateway declines, timeouts, and checkout errors for this segment."
    )
    return title, body


def build_recovery_notification(alert: dict[str, Any]) -> tuple[str, str]:
    """Build grounded (title, body) text for an automatically recovered incident."""
    slice_name = str(alert.get("slice", "Unknown segment"))
    sr_before = float(alert.get("success_rate_before", 0.0))
    daily_loss = float(alert.get("daily_loss_inr", 0.0))
    title = f"[RECOVERED] Payment performance restored · {slice_name}"
    body = (
        f"Segment {slice_name} is no longer triggering a leak alert.\n"
        f"Baseline success rate: {sr_before:g}%\n"
        f"Estimated daily revenue protected: ₹{daily_loss:,.0f}\n"
        "Verify stability across the next scheduled scan."
    )
    return title, body


def dispatch_notifications(
    alerts: list[dict[str, Any]],
    thresholds: AlertThresholds,
    channels: dict[str, str],
    previous_alerts: list[dict[str, Any]] | None = None,
    sender: Callable[[str, str, str, str], None] | None = None,
) -> dict[str, Any]:
    """Dispatch Email/Slack alerts for threshold-qualified leaks and recoveries."""
    if sender is None:
        from .delivery import deliver as default_deliver

        sender = default_deliver

    prev_map = {str(a["alert_id"]): a for a in (previous_alerts or []) if "alert_id" in a}
    curr_map = {str(a["alert_id"]): a for a in alerts if "alert_id" in a}

    actionable = filter_actionable_alerts(alerts, thresholds)
    new_or_active = [a for a in actionable if str(a.get("alert_id")) not in prev_map]
    recovered = (
        [prev_map[aid] for aid in prev_map if aid not in curr_map]
        if thresholds.notify_on_recovery
        else []
    )

    alerts_sent = 0
    recoveries_sent = 0
    failures = 0

    for channel, target in channels.items():
        if channel not in ("email", "slack") or not target:
            continue
        for alert in new_or_active:
            title, body = build_alert_notification(alert)
            try:
                sender(channel, target, title, body)
                alerts_sent += 1
            except Exception:  # noqa: BLE001 - redact provider details
                failures += 1
        for prev_alert in recovered:
            title, body = build_recovery_notification(prev_alert)
            try:
                sender(channel, target, title, body)
                recoveries_sent += 1
            except Exception:  # noqa: BLE001 - redact provider details
                failures += 1

    return {
        "alerts_notified": alerts_sent,
        "recoveries_notified": recoveries_sent,
        "failures": failures,
        "qualified_alerts": len(actionable),
        "recovered_incidents": len(recovered),
    }


def make_run_id() -> str:
    return "run_" + uuid4().hex[:12]


@dataclass
class MonitorState:
    """In-memory cursor and log for a running continuous-monitoring worker."""

    last_scanned_date: str | None = None
    last_alerts: list[dict[str, Any]] = field(default_factory=list)
    execution_log: ExecutionLog = field(default_factory=ExecutionLog)
