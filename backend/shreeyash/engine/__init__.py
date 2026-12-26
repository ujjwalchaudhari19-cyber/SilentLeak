"""SilentLeak detection engine public contract.

Exports:
    - validate_and_load(file_bytes: bytes) -> (df, validation_report)
    - run_scan(df, skip_dates, promo_dates, releases) -> list[dict]
    - build_replay_frames(df, alert_id) -> dict
"""

from __future__ import annotations

from typing import Any

import pandas as pd

from .adtributor import prune_with_adtributor
from .ingestion import derive_releases, validate_and_load
from .intelligence import analyze_seasonality, detect_recovery
from .loss_estimator import build_replay_payload, enrich_alerts
from .scanner import scan_slices
from .validator import cleanup_memory


def run_scan(
    df: pd.DataFrame,
    skip_dates: list[str] | None = None,
    promo_dates: list[str] | None = None,
    releases: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Run the full SilentLeak detection pipeline and return ranked alert objects."""
    if df is None or df.empty:
        return []

    working_df = df.copy()
    resolved_releases = releases if releases is not None else derive_releases(working_df)

    significant: list[dict[str, Any]] = []
    all_metrics: dict[Any, Any] = {}
    root_causes: list[dict[str, Any]] = []
    try:
        significant, all_metrics, _ = scan_slices(
            working_df,
            skip_dates=skip_dates,
            promo_dates=promo_dates,
        )
        root_causes = prune_with_adtributor(significant, all_metrics)
        return enrich_alerts(root_causes, working_df, releases=resolved_releases)
    finally:
        cleanup_memory(working_df, significant, all_metrics, root_causes)


def build_replay_frames(df: pd.DataFrame, alert_id: str) -> dict[str, Any]:
    """Build Day 1-21 replay frames for `alert_id` from the scanned dataset."""
    alerts = run_scan(df, skip_dates=[], promo_dates=[], releases=derive_releases(df))
    for alert in alerts:
        if alert["alert_id"] == alert_id:
            return build_replay_payload(alert)
    raise ValueError(f"Alert '{alert_id}' was not detected in the provided dataset.")


__all__ = [
    "validate_and_load",
    "run_scan",
    "build_replay_frames",
    "analyze_seasonality",
    "detect_recovery",
]
