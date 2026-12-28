"""Rupee loss estimation, severity classification, release correlation, and replay builder."""

from __future__ import annotations

import re
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

from .intelligence import (
    analyze_seasonality,
    compute_confidence,
    correlate_root_cause,
    forecast_revenue_loss,
    group_related_alerts,
)

SILENT_LEAK_DETECTION_DAY = 3
BASIC_ALERT_DAY = 21
REPLAY_HORIZON_DAYS = 21


def make_alert_id(tags: list[str]) -> str:
    """Create a deterministic, URL-safe alert_id from slice tags."""
    slug = "_".join(re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_") for t in tags)
    return f"alt_{slug}"


def classify_severity(daily_loss_inr: int, drop_pts: float) -> str:
    """Map daily rupee loss and percentage-point drop to P1 / P2 / P3."""
    if daily_loss_inr >= 25000 or drop_pts <= -30.0:
        return "P1"
    if daily_loss_inr >= 10000 or drop_pts <= -15.0:
        return "P2"
    return "P3"


def estimate_loss_range(daily_loss_inr: int, leak_days: int = 3) -> tuple[int, int]:
    """Compute (est_loss_min_inr, est_loss_max_inr) around the 3-day total loss."""
    total_loss = max(0, daily_loss_inr) * leak_days
    if total_loss == 0:
        return 0, 0

    step = 10000 if total_loss >= 50000 else 1000
    low = int(round((total_loss * (5.0 / 6.0)) / step) * step)
    high = int(round((total_loss * (7.0 / 6.0)) / step) * step)
    return max(0, low), max(low, high)


def correlate_release(
    leak_start_date: str,
    releases: list[dict[str, Any]] | None,
) -> tuple[str | None, str | None]:
    """Match leak start date to an app release on the same day or previous day."""
    if not releases or not leak_start_date:
        return None, None

    leak_dt = datetime.strptime(leak_start_date, "%Y-%m-%d")
    for rel in releases:
        rel_date_str = str(rel.get("release_date", ""))
        version = str(rel.get("app_version", "")).strip()
        if not rel_date_str or not version:
            continue
        try:
            rel_dt = datetime.strptime(rel_date_str, "%Y-%m-%d")
        except ValueError:
            continue
        if timedelta(days=0) <= (leak_dt - rel_dt) <= timedelta(days=1):
            label = version if version.lower().startswith("app ") else f"App v{version}"
            return label, label
    return None, None


def build_storewide_series(df: pd.DataFrame, max_days: int = 14) -> list[dict[str, Any]]:
    """Build storewide daily successful sales series with ±5% normal band."""
    if df.empty:
        return []

    daily = (
        df.groupby("date", as_index=False)[["attempts", "successes", "attempted_amount_inr"]]
        .sum()
        .sort_values("date", kind="mergesort")
    )
    sr = np.where(daily["attempts"] > 0, daily["successes"] / daily["attempts"], 0.0)
    daily["sales_inr"] = daily["attempted_amount_inr"] * sr

    median_sales = float(np.median(daily["sales_inr"])) if not daily.empty else 0.0
    normal_min = int(round(median_sales * 0.95))
    normal_max = int(round(median_sales * 1.05))

    tail = daily.tail(max_days)
    return [
        {
            "date": str(row["date"]),
            "sales_inr": int(round(float(row["sales_inr"]))),
            "normal_min_inr": normal_min,
            "normal_max_inr": normal_max,
        }
        for _, row in tail.iterrows()
    ]


def build_slice_series(daily_df: pd.DataFrame, max_days: int = 14) -> list[dict[str, Any]]:
    """Build slice daily success_rate, attempts, and successes series."""
    if daily_df.empty:
        return []

    ordered = daily_df.sort_index().tail(max_days)
    series: list[dict[str, Any]] = []
    for date_idx, row in ordered.iterrows():
        attempts = int(row["attempts"])
        successes = int(row["successes"])
        sr = round((successes / attempts) * 100.0, 1) if attempts > 0 else 0.0
        series.append(
            {
                "date": str(date_idx),
                "success_rate": sr,
                "attempts": attempts,
                "successes": successes,
            }
        )
    return series


def enrich_alerts(
    root_causes: list[dict[str, Any]],
    df: pd.DataFrame,
    releases: list[dict[str, Any]] | None = None,
) -> list[dict[str, Any]]:
    """Transform pruned root-cause slices into ranked Standard Alert Objects."""
    if not root_causes:
        return []

    storewide_series = build_storewide_series(df)
    seasonality = analyze_seasonality(df)
    all_dates = sorted(df["date"].astype(str).unique())
    first_date_dt = datetime.strptime(all_dates[0], "%Y-%m-%d")

    enriched: list[dict[str, Any]] = []
    for item in root_causes:
        daily_loss = int(item["daily_loss_inr"])
        est_min, est_max = estimate_loss_range(daily_loss, leak_days=len(item["leak_dates"]))
        severity = classify_severity(daily_loss, item["drop_pts"])
        trigger, release_hint = correlate_release(item["leak_dates"][0], releases)

        leak_start_dt = datetime.strptime(item["leak_dates"][0], "%Y-%m-%d")
        detected_dt = datetime.strptime(item["leak_dates"][-1], "%Y-%m-%d")
        leak_start_day = (leak_start_dt - first_date_dt).days + 1
        detected_day = (detected_dt - first_date_dt).days + 1

        day_baselines = item.get("day_baselines") or []
        last_bl = day_baselines[-1] if day_baselines else {}
        baseline_meta = {
            "method": last_bl.get("baseline_method", "same_weekday_median"),
            "valid_comparison_days": int(last_bl.get("valid_comparison_days", 0)),
            "dispersion_sr": float(last_bl.get("dispersion_sr", 0.0)),
            "ewma_sr": float(last_bl.get("ewma_sr", 0.0)),
            "adaptive_lower_sr": float(last_bl.get("adaptive_lower_sr", 0.0)),
            "adaptive_upper_sr": float(last_bl.get("adaptive_upper_sr", 1.0)),
        }

        alert_obj: dict[str, Any] = {
            "alert_id": make_alert_id(item["tags"]),
            "rank": 0,  # Assigned after sorting by daily_loss_inr descending.
            "status": "open",
            "severity": severity,
            "slice": item["slice"],
            "tags": item["tags"],
            "attempts": item["attempts"],
            "success_rate_before": item["success_rate_before"],
            "success_rate_after": item["success_rate_after"],
            "drop_pts": item["drop_pts"],
            "drop_pct": item["drop_pct"],
            "daily_loss_inr": daily_loss,
            "est_loss_min_inr": est_min,
            "est_loss_max_inr": est_max,
            "trigger": trigger,
            "release_hint": release_hint,
            "leak_start_day": leak_start_day,
            "detected_day": detected_day,
            "leak_dates": item["leak_dates"],
            "adtributor_tree": item["adtributor_tree"],
            "baseline_series": item["baseline_series"],
            "storewide_daily_series": storewide_series,
            "slice_daily_series": build_slice_series(item["daily_df"]),
            "intelligence": {
                "segment_dimensions": list(item["dims"]),
                "confidence": compute_confidence(item),
                "forecast": forecast_revenue_loss(item),
                "correlation": correlate_root_cause(item, df, release_hint=release_hint),
                "seasonality": seasonality,
                "baseline_meta": baseline_meta,
            },
        }
        enriched.append(alert_obj)

    group_related_alerts(enriched)
    enriched.sort(key=lambda a: a["daily_loss_inr"], reverse=True)
    for idx, alert in enumerate(enriched, start=1):
        alert["rank"] = idx
    return enriched


def build_replay_payload(alert: dict[str, Any]) -> dict[str, Any]:
    """Build Day 1-21 replay frames and savings KPIs for a single alert."""
    daily_loss = int(alert.get("daily_loss_inr", 0))
    silent_day = SILENT_LEAK_DETECTION_DAY
    basic_day = BASIC_ALERT_DAY

    total_basic_loss = basic_day * daily_loss
    saved_inr = max(0, basic_day - silent_day) * daily_loss
    saved_pct = int(round((saved_inr / total_basic_loss) * 100)) if total_basic_loss > 0 else 0

    days = [
        {
            "day": d,
            "daily_loss_inr": daily_loss,
            "cumulative_loss_inr": d * daily_loss,
            "saved_inr": max(0, d - silent_day) * daily_loss,
            "is_projected": d > silent_day,
        }
        for d in range(1, REPLAY_HORIZON_DAYS + 1)
    ]

    return {
        "alert_id": alert["alert_id"],
        "silent_leak_day": silent_day,
        "basic_alert_day": basic_day,
        "daily_loss_inr": daily_loss,
        "saved_inr": saved_inr,
        "saved_pct": saved_pct,
        "days": days,
    }
