"""Multi-tag slice scanner (1-3 tags), 3-day confirmation window, volume floor, and 1% BH."""

from __future__ import annotations

from datetime import datetime, timedelta
from itertools import combinations
from typing import Any

import numpy as np
import pandas as pd
from scipy.stats import binomtest

from .baseline import (
    MIN_VOLUME_FLOOR,
    compute_same_weekday_baseline_from_map,
)

SLICE_DIMENSIONS: tuple[str, ...] = ("payment_method", "device", "state")
BH_ALPHA = 0.01
CONFIRMATION_DAYS = 3


def get_test_window_dates(df: pd.DataFrame, window_days: int = CONFIRMATION_DAYS) -> list[str]:
    """Return the latest `window_days` consecutive calendar dates in `df`."""
    if df.empty or "date" not in df.columns:
        return []

    unique_dates = sorted(df["date"].astype(str).unique())
    if len(unique_dates) < window_days:
        return []

    candidate = unique_dates[-window_days:]
    dts = [datetime.strptime(d, "%Y-%m-%d") for d in candidate]
    for idx in range(1, len(dts)):
        if (dts[idx] - dts[idx - 1]) != timedelta(days=1):
            return []
    return candidate


def benjamini_hochberg(p_values: list[float], alpha: float = BH_ALPHA) -> list[bool]:
    """Apply Benjamini-Hochberg FDR control at level `alpha`."""
    m = len(p_values)
    if m == 0:
        return []

    indexed = sorted(enumerate(p_values), key=lambda x: x[1])
    max_k = -1
    for rank_idx, (_, p_val) in enumerate(indexed, start=1):
        threshold = (rank_idx / m) * alpha
        if p_val <= threshold:
            max_k = rank_idx

    rejected = [False] * m
    if max_k > 0:
        for rank_idx in range(max_k):
            orig_idx = indexed[rank_idx][0]
            rejected[orig_idx] = True
    return rejected


def scan_slices(
    df: pd.DataFrame,
    skip_dates: list[str] | None = None,
    promo_dates: list[str] | None = None,
    min_attempts: int = MIN_VOLUME_FLOOR,
    alpha: float = BH_ALPHA,
) -> tuple[list[dict[str, Any]], dict[tuple[tuple[str, str], ...], dict[str, Any]], list[str]]:
    """Scan 1-3 tag slices over the 3-day confirmation window.

    Returns:
        (significant_slices, all_slice_metrics, test_dates)
    """
    test_dates = get_test_window_dates(df, CONFIRMATION_DAYS)
    if not test_dates:
        return [], {}, []

    excluded_dates = set(skip_dates or []) | set(promo_dates or [])
    earliest_dt = datetime.strptime(str(df["date"].min()), "%Y-%m-%d")
    hist_candidates_by_test_date: dict[str, list[str]] = {}
    for td in test_dates:
        td_dt = datetime.strptime(td, "%Y-%m-%d")
        cands: list[str] = []
        wk = 1
        while True:
            hist_dt = td_dt - timedelta(days=7 * wk)
            if hist_dt < earliest_dt:
                break
            wk += 1
            hist_str = hist_dt.strftime("%Y-%m-%d")
            if hist_str not in excluded_dates:
                cands.append(hist_str)
        hist_candidates_by_test_date[td] = cands

    all_metrics: dict[tuple[tuple[str, str], ...], dict[str, Any]] = {}
    candidates: list[dict[str, Any]] = []

    for r in (1, 2, 3):
        for dim_combo in combinations(SLICE_DIMENSIONS, r):
            grouped = (
                df.groupby(list(dim_combo) + ["date"], as_index=False, sort=False)[
                    ["attempts", "successes", "attempted_amount_inr"]
                ]
                .sum()
            )

            # Build plain dict maps in a single pass instead of repeated DataFrame indexing.
            slice_maps: dict[tuple[str, ...], dict[str, tuple[int, int, float]]] = {}
            dim_cols = [grouped[c].astype(str).tolist() for c in dim_combo]
            dates_col = grouped["date"].astype(str).tolist()
            att_col = grouped["attempts"].tolist()
            succ_col = grouped["successes"].tolist()
            amt_col = grouped["attempted_amount_inr"].tolist()

            for row_idx, d_str in enumerate(dates_col):
                key_tuple = tuple(col[row_idx] for col in dim_cols)
                bucket_map = slice_maps.get(key_tuple)
                if bucket_map is None:
                    bucket_map = {}
                    slice_maps[key_tuple] = bucket_map
                bucket_map[d_str] = (
                    int(att_col[row_idx]),
                    int(succ_col[row_idx]),
                    float(amt_col[row_idx]),
                )

            for key_vals, date_map in slice_maps.items():
                dim_items = tuple(zip(dim_combo, key_vals))

                # Check that all 3 test days exist and meet the volume floor.
                day_baselines: list[dict[str, Any]] = []
                failed_floor_or_baseline = False
                for d in test_dates:
                    test_row = date_map.get(d)
                    if test_row is None or test_row[0] < min_attempts:
                        failed_floor_or_baseline = True
                        break
                    bl = compute_same_weekday_baseline_from_map(
                        date_map,
                        target_date=d,
                        candidate_hist_dates=hist_candidates_by_test_date[d],
                        min_attempts=min_attempts,
                    )
                    if bl is None:
                        failed_floor_or_baseline = True
                        break
                    day_baselines.append(bl)

                if failed_floor_or_baseline:
                    continue

                daily_slice = pd.DataFrame(
                    [
                        {
                            "date": d_k,
                            "attempts": v[0],
                            "successes": v[1],
                            "attempted_amount_inr": v[2],
                        }
                        for d_k, v in sorted(date_map.items())
                    ]
                ).set_index("date")

                total_attempts = sum(b["attempts"] for b in day_baselines)
                total_successes = sum(b["successes"] for b in day_baselines)
                mean_attempts = int(round(total_attempts / CONFIRMATION_DAYS))

                # Weighted baseline success rate across the 3 test days.
                weighted_base_sr = (
                    sum(b["attempts"] * b["baseline_sr"] for b in day_baselines)
                    / total_attempts
                )
                actual_sr = total_successes / total_attempts

                drop_pts = round((actual_sr - weighted_base_sr) * 100.0, 1)
                drop_pct = (
                    round(((actual_sr - weighted_base_sr) / weighted_base_sr) * 100.0, 1)
                    if weighted_base_sr > 0
                    else 0.0
                )

                daily_losses = [
                    max(0.0, b["attempted_amount_inr"] * (b["baseline_sr"] - b["actual_sr"]))
                    for b in day_baselines
                ]
                daily_loss_inr = float(np.mean(daily_losses))
                lost_successes = float(
                    np.mean(
                        [
                            max(0.0, b["attempts"] * (b["baseline_sr"] - b["actual_sr"]))
                            for b in day_baselines
                        ]
                    )
                )

                # Build representative baseline_series (from latest test day, or 3-day average).
                last_bl = day_baselines[-1]
                wk_revs = last_bl["weekly_revs"]
                baseline_series = {
                    "wk_minus_4": wk_revs.get("wk_minus_4") or 0,
                    "wk_minus_3": wk_revs.get("wk_minus_3") or 0,
                    "wk_minus_2": wk_revs.get("wk_minus_2") or 0,
                    "wk_minus_1": wk_revs.get("wk_minus_1") or 0,
                    "median": int(round(last_bl["baseline_revenue_inr"])),
                    "actual": int(round(last_bl["actual_revenue_inr"])),
                }

                slice_record: dict[str, Any] = {
                    "dim_items": dim_items,
                    "dims": dim_combo,
                    "tags": [v for _, v in dim_items],
                    "slice": " × ".join(v for _, v in dim_items),
                    "attempts": mean_attempts,
                    "success_rate_before": round(weighted_base_sr * 100.0, 1),
                    "success_rate_after": round(actual_sr * 100.0, 1),
                    "drop_pts": drop_pts,
                    "drop_pct": drop_pct,
                    "daily_loss_inr": int(round(daily_loss_inr)),
                    "raw_daily_loss_inr": daily_loss_inr,
                    "raw_lost_successes": lost_successes,
                    "leak_dates": list(test_dates),
                    "baseline_series": baseline_series,
                    "daily_df": daily_slice,
                    "day_baselines": day_baselines,
                    "daily_losses": daily_losses,
                }
                all_metrics[dim_items] = slice_record

                # Require statistically significant degradation on each of the 3 consecutive test days.
                if drop_pts > -2.0 or not all(b["actual_sr"] < b["baseline_sr"] for b in day_baselines):
                    continue
                per_day_pvals = [
                    float(
                        binomtest(
                            k=b["successes"],
                            n=b["attempts"],
                            p=min(max(b["baseline_sr"], 1e-6), 1.0 - 1e-6),
                            alternative="less",
                        ).pvalue
                    )
                    for b in day_baselines
                ]
                if not all(p < 0.01 for p in per_day_pvals):
                    continue

                p_null = min(max(weighted_base_sr, 1e-6), 1.0 - 1e-6)
                p_val = float(
                    binomtest(k=total_successes, n=total_attempts, p=p_null, alternative="less").pvalue
                )
                slice_record["p_value"] = p_val
                candidates.append(slice_record)

    if not candidates:
        return [], all_metrics, test_dates

    rejected = benjamini_hochberg([c["p_value"] for c in candidates], alpha=alpha)
    significant = [c for c, is_sig in zip(candidates, rejected) if is_sig]
    return significant, all_metrics, test_dates
