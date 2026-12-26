"""4-week same-weekday median baseline estimation with promo/leak date masking."""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any

import numpy as np
import pandas as pd

MIN_VOLUME_FLOOR = 30
LOOKBACK_WEEKS = (4, 3, 2, 1)


def _to_date(date_str: str) -> datetime:
    return datetime.strptime(date_str, "%Y-%m-%d")


def compute_same_weekday_baseline(
    daily_slice: pd.DataFrame,
    target_date: str,
    excluded_dates: set[str],
    min_attempts: int = MIN_VOLUME_FLOOR,
) -> dict[str, Any] | None:
    """Compute 4-week same-weekday median baseline for a single target date.

    Masks (`excluded_dates` = promo_dates | skip_dates) apply ONLY to historical
    comparison dates (Wk -4 .. Wk -1), never to `target_date`.
    Every comparison day used must have `attempts >= min_attempts`.
    """
    if daily_slice.empty or target_date not in daily_slice.index:
        return None

    target_dt = _to_date(target_date)
    valid_rates: list[float] = []
    valid_revs: list[float] = []
    weekly_revs: dict[str, int | None] = {}

    for wk in LOOKBACK_WEEKS:
        key = f"wk_minus_{wk}"
        hist_date = (target_dt - timedelta(days=7 * wk)).strftime("%Y-%m-%d")

        if hist_date in excluded_dates or hist_date not in daily_slice.index:
            weekly_revs[key] = None
            continue

        row = daily_slice.loc[hist_date]
        attempts = int(row["attempts"])
        if attempts < min_attempts:
            weekly_revs[key] = None
            continue

        successes = int(row["successes"])
        amount = float(row["attempted_amount_inr"])
        sr = successes / attempts
        succ_rev = amount * sr

        valid_rates.append(sr)
        valid_revs.append(succ_rev)
        weekly_revs[key] = int(round(succ_rev))

    if not valid_rates:
        return None

    target_row = daily_slice.loc[target_date]
    t_attempts = int(target_row["attempts"])
    t_successes = int(target_row["successes"])
    t_amount = float(target_row["attempted_amount_inr"])
    t_sr = t_successes / t_attempts if t_attempts > 0 else 0.0
    t_actual_rev = t_amount * t_sr

    median_sr = float(np.median(valid_rates))
    median_rev = float(np.median(valid_revs))

    return {
        "target_date": target_date,
        "valid_comparison_days": len(valid_rates),
        "baseline_sr": median_sr,
        "actual_sr": t_sr,
        "attempts": t_attempts,
        "successes": t_successes,
        "attempted_amount_inr": t_amount,
        "baseline_revenue_inr": median_rev,
        "actual_revenue_inr": t_actual_rev,
        "weekly_revs": weekly_revs,
    }
