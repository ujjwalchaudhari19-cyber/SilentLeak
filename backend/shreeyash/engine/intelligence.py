"""Phase 2 intelligence layer for SilentLeak detection engine.

Provides pure-math, zero-PII intelligence on top of the core scan pipeline:
- Seasonality detection (weekend vs weekday, recurring spike/festival days)
- Confidence scoring (0-100 deterministic breakdown)
- Revenue loss forecasting (7d / 14d / 30d projections with uncertainty band)
- Intelligent alert grouping (overlapping windows with shared dims/release)
- Root-cause correlation across payment_method, device, state, and app_version
- Automatic recovery detection
"""

from __future__ import annotations

import hashlib
import math
from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd


def analyze_seasonality(df: pd.DataFrame) -> dict[str, Any]:
    """Summarize weekend patterns, weekly cycle strength, and spike dates."""
    if df is None or df.empty or "date" not in df.columns:
        return {
            "weekend_volume_ratio": 1.0,
            "weekend_sr_delta_pts": 0.0,
            "weekly_cycle_strength": 0.0,
            "detected_spike_dates": [],
        }

    daily = (
        df.groupby("date", as_index=False)[
            ["attempts", "successes", "attempted_amount_inr"]
        ]
        .sum()
        .sort_values("date", kind="mergesort")
    )
    if len(daily) < 7:
        return {
            "weekend_volume_ratio": 1.0,
            "weekend_sr_delta_pts": 0.0,
            "weekly_cycle_strength": 0.0,
            "detected_spike_dates": [],
        }

    daily["dt"] = pd.to_datetime(daily["date"])
    daily["dow"] = daily["dt"].dt.day_of_week
    daily["is_weekend"] = daily["dow"] >= 5
    daily["sr"] = np.where(
        daily["attempts"] > 0, daily["successes"] / daily["attempts"], 0.0
    )

    wkday = daily[~daily["is_weekend"]]
    wkend = daily[daily["is_weekend"]]

    if not wkday.empty and not wkend.empty:
        wkday_vol = float(wkday["attempts"].mean())
        wkend_vol = float(wkend["attempts"].mean())
        weekend_volume_ratio = round(wkend_vol / wkday_vol, 2) if wkday_vol > 0 else 1.0
        weekend_sr_delta_pts = round(
            (float(wkend["sr"].mean()) - float(wkday["sr"].mean())) * 100.0, 2
        )
    else:
        weekend_volume_ratio = 1.0
        weekend_sr_delta_pts = 0.0

    # Weekly cycle strength: ratio of between-weekday std to overall daily volume std.
    overall_std = float(daily["attempts"].std(ddof=0))
    dow_means = daily.groupby("dow")["attempts"].mean()
    dow_std = float(dow_means.std(ddof=0)) if len(dow_means) > 1 else 0.0
    weekly_cycle_strength = (
        round(min(1.0, dow_std / overall_std), 2) if overall_std > 0 else 0.0
    )

    # Robust spike / festival / sale detection via MAD on daily attempts.
    median_vol = float(np.median(daily["attempts"]))
    mad_vol = float(np.median(np.abs(daily["attempts"] - median_vol)))
    spike_threshold = median_vol + 2.5 * max(mad_vol * 1.4826, median_vol * 0.12)
    spike_dates = [
        str(row["date"])
        for _, row in daily.iterrows()
        if float(row["attempts"]) > spike_threshold
    ]

    return {
        "weekend_volume_ratio": weekend_volume_ratio,
        "weekend_sr_delta_pts": weekend_sr_delta_pts,
        "weekly_cycle_strength": weekly_cycle_strength,
        "detected_spike_dates": spike_dates[-10:],
    }


def compute_confidence(
    slice_record: dict[str, Any],
    min_attempts: int = 30,
) -> dict[str, Any]:
    """Compute a deterministic 0-100 confidence score with component breakdown."""
    p_val = float(slice_record.get("p_value", 1.0))
    attempts = int(slice_record.get("attempts", 0))
    day_baselines = slice_record.get("day_baselines") or []
    daily_losses = slice_record.get("daily_losses") or []

    # 1. Statistical strength (0-35): saturates around p <= 1e-7.
    neg_log_p = min(7.0, -math.log10(max(p_val, 1e-12)))
    stat_score = round((neg_log_p / 7.0) * 35.0, 1)

    # 2. Sample size adequacy (0-25): scales smoothly from floor up to 5x floor.
    ratio = attempts / max(1, min_attempts)
    sample_score = round(min(1.0, max(0.0, math.log1p(ratio) / math.log1p(5.0))) * 25.0, 1)

    # 3. Baseline stability (0-20): rewards >=4 valid comparison weeks & low dispersion.
    if day_baselines:
        avg_valid = float(
            np.mean([b.get("valid_comparison_days", 0) for b in day_baselines])
        )
        avg_disp = float(np.mean([b.get("dispersion_sr", 0.0) for b in day_baselines]))
        coverage_factor = min(1.0, avg_valid / 4.0)
        stability_factor = max(0.0, 1.0 - min(1.0, avg_disp / 0.10))
        stability_score = round((0.6 * coverage_factor + 0.4 * stability_factor) * 20.0, 1)
    else:
        stability_score = 10.0

    # 4. Consistency across confirmation window (0-20): low coefficient of variation.
    if len(daily_losses) >= 2 and float(np.mean(daily_losses)) > 0:
        cv = float(np.std(daily_losses) / np.mean(daily_losses))
        consistency_score = round(max(0.0, 1.0 - min(1.0, cv)) * 20.0, 1)
    else:
        consistency_score = 16.0

    total = int(round(min(100.0, max(0.0, stat_score + sample_score + stability_score + consistency_score))))
    label = "high" if total >= 80 else ("medium" if total >= 55 else "low")

    return {
        "score": total,
        "label": label,
        "statistical_strength": stat_score,
        "sample_size_adequacy": sample_score,
        "baseline_stability": stability_score,
        "consistency": consistency_score,
    }


def forecast_revenue_loss(slice_record: dict[str, Any]) -> dict[str, Any]:
    """Estimate forward unmitigated loss if the leak remains unresolved."""
    daily_loss = max(0.0, float(slice_record.get("raw_daily_loss_inr", slice_record.get("daily_loss_inr", 0))))
    daily_losses = [max(0.0, float(x)) for x in (slice_record.get("daily_losses") or [])]

    if len(daily_losses) >= 2 and daily_loss > 0:
        std_loss = float(np.std(daily_losses, ddof=0))
        # Relative uncertainty band clamped to [10%, 40%].
        rel_band = min(0.40, max(0.10, (std_loss / daily_loss) * 1.25))
        slope = (daily_losses[-1] - daily_losses[0]) / max(1, len(daily_losses) - 1)
        rel_slope = slope / daily_loss
        if rel_slope > 0.12:
            trend = "accelerating"
        elif rel_slope < -0.12:
            trend = "easing"
        else:
            trend = "steady"
    else:
        rel_band = 0.17
        trend = "steady"

    proj_7d = int(round(daily_loss * 7))
    proj_14d = int(round(daily_loss * 14))
    proj_30d = int(round(daily_loss * 30))

    return {
        "projected_7d_loss_inr": proj_7d,
        "projected_14d_loss_inr": proj_14d,
        "projected_30d_loss_inr": proj_30d,
        "forecast_7d_low_inr": int(round(proj_7d * (1.0 - rel_band))),
        "forecast_7d_high_inr": int(round(proj_7d * (1.0 + rel_band))),
        "trend": trend,
    }


def correlate_root_cause(
    slice_record: dict[str, Any],
    df: pd.DataFrame,
    release_hint: str | None = None,
) -> dict[str, Any]:
    """Compare sibling payment_method, device, state, and app_version cohorts."""
    dim_items: tuple[tuple[str, str], ...] = slice_record.get("dim_items") or ()
    leak_dates: list[str] = list(slice_record.get("leak_dates") or [])
    if df.empty or not dim_items or not leak_dates:
        return {
            "primary_correlator": "isolated_slice",
            "sibling_drop_pts": {},
            "app_version_shift": None,
        }

    leak_set = set(leak_dates)
    leak_df = df[df["date"].astype(str).isin(leak_set)]
    prior_df = df[~df["date"].astype(str).isin(leak_set)]

    def _sr(frame: pd.DataFrame) -> float | None:
        if frame.empty:
            return None
        att = float(frame["attempts"].sum())
        if att < 10:
            return None
        return float(frame["successes"].sum()) / att

    sibling_drop_pts: dict[str, float] = {}
    dim_map = dict(dim_items)

    # Check if sibling values in each dimension dropped during the same leak window.
    for dim, val in dim_items:
        mask_leak = (leak_df[dim].astype(str) != val)
        mask_prior = (prior_df[dim].astype(str) != val)
        for other_dim, other_val in dim_map.items():
            if other_dim == dim:
                continue
            mask_leak &= (leak_df[other_dim].astype(str) == other_val)
            mask_prior &= (prior_df[other_dim].astype(str) == other_val)
        sr_l = _sr(leak_df[mask_leak])
        sr_p = _sr(prior_df[mask_prior])
        if sr_l is not None and sr_p is not None:
            sibling_drop_pts[dim] = round((sr_l - sr_p) * 100.0, 1)

    # Determine primary correlating dimension.
    primary_correlator = "isolated_slice"
    if release_hint:
        primary_correlator = "app_version"
    elif sibling_drop_pts:
        worst_dim, worst_drop = min(sibling_drop_pts.items(), key=lambda kv: kv[1])
        if worst_drop <= -5.0:
            primary_correlator = worst_dim

    # App version shift inside the leak window for this slice.
    app_version_shift: str | None = None
    if "app_version" in df.columns:
        slice_mask_l = pd.Series(True, index=leak_df.index)
        slice_mask_p = pd.Series(True, index=prior_df.index)
        for dim, val in dim_items:
            slice_mask_l &= (leak_df[dim].astype(str) == val)
            slice_mask_p &= (prior_df[dim].astype(str) == val)
        leak_versions = sorted(leak_df[slice_mask_l]["app_version"].astype(str).unique())
        prior_versions = sorted(prior_df[slice_mask_p]["app_version"].astype(str).unique())
        new_versions = [v for v in leak_versions if v not in prior_versions]
        if new_versions and prior_versions:
            app_version_shift = f"{prior_versions[-1]} -> {new_versions[-1]}"

    return {
        "primary_correlator": primary_correlator,
        "sibling_drop_pts": sibling_drop_pts,
        "app_version_shift": app_version_shift,
    }


def group_related_alerts(alerts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group related alerts sharing overlapping leak_dates and a tag or release_hint."""
    n = len(alerts)
    if n == 0:
        return alerts

    parent = list(range(n))

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    def union(a: int, b: int) -> None:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[rb] = ra

    for i in range(n):
        dates_i = set(alerts[i].get("leak_dates") or [])
        tags_i = set(alerts[i].get("tags") or [])
        rel_i = alerts[i].get("release_hint")
        for j in range(i + 1, n):
            dates_j = set(alerts[j].get("leak_dates") or [])
            if not (dates_i & dates_j):
                continue
            tags_j = set(alerts[j].get("tags") or [])
            rel_j = alerts[j].get("release_hint")
            if (tags_i & tags_j) or (rel_i and rel_i == rel_j):
                union(i, j)

    clusters: dict[int, list[int]] = {}
    for idx in range(n):
        clusters.setdefault(find(idx), []).append(idx)

    for members in clusters.values():
        member_ids = sorted(alerts[i]["alert_id"] for i in members)
        digest = hashlib.sha1("|".join(member_ids).encode("utf-8")).hexdigest()[:8]
        group_id = f"grp_{digest}"
        for idx in members:
            intel = alerts[idx].setdefault("intelligence", {})
            intel["group_id"] = group_id
            intel["group_size"] = len(member_ids)
            intel["related_alert_ids"] = [
                aid for aid in member_ids if aid != alerts[idx]["alert_id"]
            ]

    return alerts


def detect_recovery(
    df: pd.DataFrame,
    alert: dict[str, Any],
    fixed_on: str | None = None,
    min_attempts: int = 30,
    tolerance_pts: float = 2.0,
) -> dict[str, Any]:
    """Check whether a previously degraded slice has returned to baseline."""
    if df is None or df.empty:
        return {
            "status": "insufficient",
            "recovered_rate": None,
            "estimated_recovered_daily_inr": 0,
            "days_checked": 0,
            "recovery_dates": [],
        }

    baseline_sr = float(alert.get("success_rate_before", 0.0))
    after_sr = float(alert.get("success_rate_after", 0.0))
    daily_loss = float(alert.get("daily_loss_inr", 0.0))
    tags: list[str] = list(alert.get("tags") or [])
    leak_dates: list[str] = list(alert.get("leak_dates") or [])

    anchor_str = fixed_on or (leak_dates[-1] if leak_dates else None)
    if not anchor_str:
        return {
            "status": "insufficient",
            "recovered_rate": None,
            "estimated_recovered_daily_inr": 0,
            "days_checked": 0,
            "recovery_dates": [],
        }

    end_date = datetime.strptime(str(df["date"].max())[:10], "%Y-%m-%d")
    anchor_date = datetime.strptime(str(anchor_str)[:10], "%Y-%m-%d")
    window = [(end_date - timedelta(days=i)).strftime("%Y-%m-%d") for i in (2, 1, 0)]
    if datetime.strptime(window[0], "%Y-%m-%d") <= anchor_date:
        return {
            "status": "pending",
            "recovered_rate": None,
            "estimated_recovered_daily_inr": 0,
            "days_checked": 0,
            "recovery_dates": [],
        }

    recent = df[df["date"].astype(str).isin(window)]
    dims = ("payment_method", "device", "state")
    from itertools import combinations

    matches = []
    for key_combo in combinations(dims, len(tags)):
        group = recent
        for col, val in zip(key_combo, tags):
            group = group[group[col].astype(str) == val]
        if not group.empty:
            matches.append(group)

    if len(matches) != 1:
        return {
            "status": "insufficient",
            "recovered_rate": None,
            "estimated_recovered_daily_inr": 0,
            "days_checked": 0,
            "recovery_dates": [],
        }

    totals = matches[0].groupby("date")[["attempts", "successes"]].sum()
    if len(totals) < 3 or int(totals["attempts"].min()) < min_attempts:
        return {
            "status": "insufficient",
            "recovered_rate": None,
            "estimated_recovered_daily_inr": 0,
            "days_checked": len(totals),
            "recovery_dates": sorted(str(d) for d in totals.index),
        }

    rates = 100.0 * totals["successes"] / totals["attempts"]
    avg_rate = round(
        float(100.0 * totals["successes"].sum() / totals["attempts"].sum()), 2
    )
    if float(rates.min()) >= baseline_sr - tolerance_pts:
        status = "recovered"
        recovered_daily = int(round(daily_loss))
    elif avg_rate > after_sr + tolerance_pts:
        status = "partial"
        span = max(0.01, baseline_sr - after_sr)
        fraction = min(1.0, max(0.0, (avg_rate - after_sr) / span))
        recovered_daily = int(round(daily_loss * fraction))
    else:
        status = "degraded"
        recovered_daily = 0

    return {
        "status": status,
        "recovered_rate": avg_rate,
        "estimated_recovered_daily_inr": recovered_daily,
        "days_checked": len(totals),
        "recovery_dates": sorted(str(d) for d in totals.index),
    }
