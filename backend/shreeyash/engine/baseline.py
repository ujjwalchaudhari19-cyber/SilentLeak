"""4-week same-weekday median baseline estimation with promo/leak date masking."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

MIN_VOLUME_FLOOR = 30
TARGET_COMPARISON_WEEKS = 4


def _to_date(date_str: str) -> datetime:
    return datetime.strptime(date_str, "%Y-%m-%d")


def compute_same_weekday_baseline_from_map(
    date_map: dict[str, tuple[int, int, float]],
    target_date: str,
    candidate_hist_dates: list[str],
    min_attempts: int = MIN_VOLUME_FLOOR,
) -> dict[str, Any] | None:
    """Fast dict-based 4-week same-weekday median baseline using precomputed candidate dates."""
    target_row = date_map.get(target_date)
    if target_row is None:
        return None

    valid_rates: list[float] = []
    valid_revs: list[float] = []
    comparison_dates: list[str] = []

    for hist_date in candidate_hist_dates:
        row = date_map.get(hist_date)
        if row is None:
            continue
        attempts, successes, amount = row
        if attempts < min_attempts:
            continue

        sr = successes / attempts
        succ_rev = amount * sr
        valid_rates.append(sr)
        valid_revs.append(succ_rev)
        comparison_dates.append(hist_date)
        if len(valid_rates) >= TARGET_COMPARISON_WEEKS:
            break

    if not valid_rates:
        return None

    ordered_revs = list(reversed(valid_revs))
    padded: list[float | None] = [None] * (TARGET_COMPARISON_WEEKS - len(ordered_revs)) + ordered_revs
    weekly_revs: dict[str, int | None] = {
        "wk_minus_4": int(round(padded[0])) if padded[0] is not None else None,
        "wk_minus_3": int(round(padded[1])) if padded[1] is not None else None,
        "wk_minus_2": int(round(padded[2])) if padded[2] is not None else None,
        "wk_minus_1": int(round(padded[3])) if padded[3] is not None else None,
    }

    t_attempts, t_successes, t_amount = target_row
    t_sr = t_successes / t_attempts if t_attempts > 0 else 0.0
    t_actual_rev = t_amount * t_sr

    median_sr = float(np.median(valid_rates))
    median_rev = float(np.median(valid_revs))

    # Adaptive dispersion (MAD scaled to sigma) and EWMA over chronological rates.
    ordered_rates = list(reversed(valid_rates))
    mad = float(np.median([abs(r - median_sr) for r in ordered_rates]))
    dispersion_sr = round(mad * 1.4826, 4)

    alpha_ewma = 0.4
    ewma_sr = ordered_rates[0]
    for rate in ordered_rates[1:]:
        ewma_sr = alpha_ewma * rate + (1.0 - alpha_ewma) * ewma_sr

    # Adaptive bounds learned per slice (floor of 1.5pp for noise resilience).
    band = max(0.015, 2.0 * dispersion_sr)
    adaptive_lower_sr = max(0.0, round(median_sr - band, 4))
    adaptive_upper_sr = min(1.0, round(median_sr + band, 4))

    return {
        "target_date": target_date,
        "valid_comparison_days": len(valid_rates),
        "comparison_dates": list(reversed(comparison_dates)),
        "baseline_sr": median_sr,
        "actual_sr": t_sr,
        "attempts": t_attempts,
        "successes": t_successes,
        "attempted_amount_inr": t_amount,
        "baseline_revenue_inr": median_rev,
        "actual_revenue_inr": t_actual_rev,
        "weekly_revs": weekly_revs,
        "dispersion_sr": dispersion_sr,
        "ewma_sr": round(float(ewma_sr), 4),
        "adaptive_lower_sr": adaptive_lower_sr,
        "adaptive_upper_sr": adaptive_upper_sr,
        "baseline_method": "same_weekday_median",
    }


def compute_same_weekday_baseline(
    daily_slice: pd.DataFrame,
    target_date: str,
    excluded_dates: set[str],
    min_attempts: int = MIN_VOLUME_FLOOR,
) -> dict[str, Any] | None:
    """Compute 4-week same-weekday median baseline for a single target date.

    Masks (`excluded_dates` = promo_dates | skip_dates) apply ONLY to historical
    comparison dates, never to `target_date`. When a same-weekday date is masked
    or below `min_attempts`, the lookback steps earlier (Wk -5, Wk -6, ...) within
    the available history to replace it up to 4 valid comparisons.
    """
    if daily_slice.empty or target_date not in daily_slice.index:
        return None

    target_dt = _to_date(target_date)
    earliest_dt = _to_date(str(daily_slice.index.min()))

    candidate_hist_dates: list[str] = []
    wk = 1
    while True:
        hist_dt = target_dt - timedelta(days=7 * wk)
        if hist_dt < earliest_dt:
            break
        wk += 1
        hist_date = hist_dt.strftime("%Y-%m-%d")
        if hist_date not in excluded_dates and hist_date in daily_slice.index:
            candidate_hist_dates.append(hist_date)

    date_map = {
        str(idx): (int(row["attempts"]), int(row["successes"]), float(row["attempted_amount_inr"]))
        for idx, row in daily_slice.iterrows()
    }
    return compute_same_weekday_baseline_from_map(
        date_map,
        target_date=target_date,
        candidate_hist_dates=candidate_hist_dates,
        min_attempts=min_attempts,
    )
