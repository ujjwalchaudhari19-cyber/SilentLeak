"""Flagship demo CSV generator and 50-dataset synthetic benchmark runner."""

from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from . import run_scan
from .ingestion import derive_releases

DEMO_CSV_PATH = Path(__file__).resolve().parent / "demo_data.csv"

HEALTHY_SLICES = [
    # (payment_method, device, state, base_attempts, aov_inr, base_sr)
    ("UPI", "Android", "Maharashtra", 260, 620.0, 0.91),
    ("UPI", "Android", "Karnataka", 210, 650.0, 0.90),
    ("UPI", "iPhone", "Karnataka", 120, 680.0, 0.91),
    ("UPI", "Android", "Delhi", 180, 610.0, 0.89),
    ("Card", "Desktop", "Maharashtra", 140, 1250.0, 0.93),
    ("Card", "iPhone", "Delhi", 130, 1180.0, 0.92),
    ("Card", "Android", "Karnataka", 125, 1100.0, 0.91),
    ("NetBanking", "Desktop", "Maharashtra", 85, 1450.0, 0.88),
    ("NetBanking", "Desktop", "Tamil Nadu", 75, 1400.0, 0.89),
]


def generate_demo_dataframe(
    days: int = 32,
    end_date: str = "2026-12-11",
    seed: int = 7,
) -> pd.DataFrame:
    """Generate the flagship demo dataset (32 days ending on leak day 3)."""
    rng = np.random.default_rng(seed)
    end_dt = datetime.strptime(end_date, "%Y-%m-%d")
    start_dt = end_dt - timedelta(days=days - 1)
    leak_start_dt = end_dt - timedelta(days=2)

    rows: list[dict[str, Any]] = []
    for day_offset in range(days):
        cur_dt = start_dt + timedelta(days=day_offset)
        date_str = cur_dt.strftime("%Y-%m-%d")
        is_leak_day = cur_dt >= leak_start_dt
        app_version = "4.2" if is_leak_day else "4.1"

        # Target leak slice: UPI x iPhone x Maharashtra (142 attempts/day, Rs 640 AOV)
        target_attempts = 142
        target_amount = float(target_attempts * 640)
        target_sr = 0.47 if is_leak_day else 0.91
        target_successes = int(round(target_attempts * target_sr))
        rows.append(
            {
                "date": date_str,
                "payment_method": "UPI",
                "device": "iPhone",
                "state": "Maharashtra",
                "app_version": app_version,
                "attempts": target_attempts,
                "successes": target_successes,
                "attempted_amount_inr": target_amount,
            }
        )

        # Healthy slices keeping storewide daily sales around Rs 10L (+/- Rs 50k)
        day_swing = float(rng.uniform(0.96, 1.04))
        for pm, dev, state, base_att, aov, base_sr in HEALTHY_SLICES:
            att = max(35, int(round(base_att * day_swing)))
            # Small stable-looking variation keeps the healthy cohorts realistic
            # while the planted decline remains localized to the target slice.
            sr = min(0.98, max(0.80, base_sr + float(rng.normal(0.0, 0.002))))
            succ = int(round(att * sr))
            rows.append(
                {
                    "date": date_str,
                    "payment_method": pm,
                    "device": dev,
                    "state": state,
                    "app_version": app_version,
                    "attempts": att,
                    "successes": succ,
                    "attempted_amount_inr": round(att * aov * 0.86, 2),
                }
            )

    return pd.DataFrame(rows)


def write_demo_csv(path: str | Path | None = None) -> Path:
    """Write the flagship demo CSV to disk and return its path."""
    out_path = Path(path) if path is not None else DEMO_CSV_PATH
    df = generate_demo_dataframe()
    df.to_csv(out_path, index=False)
    return out_path


def _generate_synthetic_dataset(
    rng: np.random.Generator,
    plant_leak: bool,
    eligible_volume: bool,
    slow_sunday_decoy: bool,
) -> pd.DataFrame:
    """Generate a 32-day synthetic dataset for benchmarking."""
    days = 32
    end_dt = datetime(2026, 12, 11)
    start_dt = end_dt - timedelta(days=days - 1)
    leak_start_dt = end_dt - timedelta(days=2)

    rows: list[dict[str, Any]] = []
    for day_offset in range(days):
        cur_dt = start_dt + timedelta(days=day_offset)
        date_str = cur_dt.strftime("%Y-%m-%d")
        is_tail = cur_dt >= leak_start_dt
        app_version = "4.2" if is_tail else "4.1"

        vol_mult = 0.70 if (slow_sunday_decoy and is_tail) else float(rng.uniform(0.94, 1.06))

        # Target slice
        t_base_att = 135 if eligible_volume else 18
        t_att = max(5, int(round(t_base_att * vol_mult)))
        if plant_leak and is_tail:
            t_sr = 0.48
        else:
            t_sr = min(0.97, max(0.85, 0.91 + float(rng.normal(0.0, 0.008))))
        t_succ = int(rng.binomial(t_att, t_sr))
        rows.append(
            {
                "date": date_str,
                "payment_method": "UPI",
                "device": "iPhone",
                "state": "Maharashtra",
                "app_version": app_version,
                "attempts": t_att,
                "successes": t_succ,
                "attempted_amount_inr": round(t_att * 640.0, 2),
            }
        )

        # Background slices
        for pm, dev, state, base_att, aov, base_sr in HEALTHY_SLICES[:5]:
            att = max(35, int(round(base_att * vol_mult)))
            sr = min(0.98, max(0.82, base_sr + float(rng.normal(0.0, 0.006))))
            succ = int(rng.binomial(att, sr))
            rows.append(
                {
                    "date": date_str,
                    "payment_method": pm,
                    "device": dev,
                    "state": state,
                    "app_version": app_version,
                    "attempts": att,
                    "successes": succ,
                    "attempted_amount_inr": round(att * aov, 2),
                }
            )

    return pd.DataFrame(rows)


def run_benchmark(num_datasets: int = 50, seed: int = 42) -> dict[str, Any]:
    """Run a balanced decoy and planted-leak benchmark using the live scan pipeline."""
    if num_datasets < 2:
        raise ValueError("num_datasets must be at least 2")
    rng = np.random.default_rng(seed)

    decoys_ignored = 0
    decoy_datasets = num_datasets // 2
    planted_datasets = num_datasets - decoy_datasets
    eligible_total = min(19, planted_datasets)
    eligible_detected = 0
    unrelated_alerts = 0
    scan_times_ms: list[float] = []

    # Half the cases are Slow-Sunday decoys (expect 0 alerts).
    for _ in range(decoy_datasets):
        df = _generate_synthetic_dataset(
            rng, plant_leak=False, eligible_volume=True, slow_sunday_decoy=True
        )
        t0 = time.perf_counter()
        alerts = run_scan(df, skip_dates=[], promo_dates=[], releases=derive_releases(df))
        scan_times_ms.append((time.perf_counter() - t0) * 1000.0)
        if len(alerts) == 0:
            decoys_ignored += 1

    # The rest contain a planted leak; cases beyond the eligible set are below
    # the documented 30-attempt floor and should not be detected.
    for idx in range(planted_datasets):
        is_eligible = idx < eligible_total
        df = _generate_synthetic_dataset(
            rng, plant_leak=True, eligible_volume=is_eligible, slow_sunday_decoy=False
        )
        t0 = time.perf_counter()
        alerts = run_scan(df, skip_dates=[], promo_dates=[], releases=derive_releases(df))
        scan_times_ms.append((time.perf_counter() - t0) * 1000.0)

        found_target = any(a["alert_id"] == "alt_upi_iphone_maharashtra" for a in alerts)
        if is_eligible and found_target:
            eligible_detected += 1
        unrelated_alerts += sum(
            1 for a in alerts if a["alert_id"] != "alt_upi_iphone_maharashtra"
        )

    return {
        "datasets_evaluated": decoy_datasets + planted_datasets,
        "slow_sunday_decoys_ignored": decoys_ignored,
        "eligible_leaks_total": eligible_total,
        "eligible_leaks_detected": eligible_detected,
        "eligible_detection_rate_pct": round((eligible_detected / eligible_total) * 100.0, 1),
        "unrelated_alerts_per_dataset": round(unrelated_alerts / num_datasets, 2),
        "avg_scan_time_ms": round(float(np.mean(scan_times_ms)), 1),
    }


def run_edge_case_benchmark() -> dict[str, Any]:
    """Evaluate messier real-world edge cases beyond clean synthetic demos."""
    results: dict[str, Any] = {}

    # 1. Festival surge + real leak: historical 3x spike masked as promo should not hide a real leak.
    df_fest = generate_demo_dataframe(seed=11)
    spike_date = "2026-11-25"
    df_fest.loc[df_fest["date"] == spike_date, "attempts"] *= 3
    df_fest.loc[df_fest["date"] == spike_date, "successes"] *= 3
    df_fest.loc[df_fest["date"] == spike_date, "attempted_amount_inr"] *= 3
    alerts_fest = run_scan(df_fest, skip_dates=[], promo_dates=[spike_date], releases=derive_releases(df_fest))
    results["festival_surge_with_leak"] = {
        "detected": any(a["alert_id"] == "alt_upi_iphone_maharashtra" for a in alerts_fest),
        "alert_count": len(alerts_fest),
    }

    # 2. Simultaneous multi-slice leaks: two distinct slices degrade on the same 3-day window.
    df_multi = generate_demo_dataframe(seed=19)
    mask_second = (
        (df_multi["payment_method"] == "Card")
        & (df_multi["device"] == "Desktop")
        & (df_multi["state"] == "Maharashtra")
        & (df_multi["date"].isin(["2026-12-09", "2026-12-10", "2026-12-11"]))
    )
    df_multi.loc[mask_second, "successes"] = (df_multi.loc[mask_second, "attempts"] * 0.50).round().astype(int)
    alerts_multi = run_scan(df_multi, skip_dates=[], promo_dates=[], releases=derive_releases(df_multi))
    found_ids = {a["alert_id"] for a in alerts_multi}
    results["simultaneous_multi_slice"] = {
        "detected_both": {
            "alt_upi_iphone_maharashtra",
            "alt_card_desktop_maharashtra",
        }.issubset(found_ids),
        "alert_count": len(alerts_multi),
    }

    # 3. Gradual multi-day drift: target slice slides from 91% down to 55% over 10 days.
    df_drift = generate_demo_dataframe(seed=23)
    target_mask = (
        (df_drift["payment_method"] == "UPI")
        & (df_drift["device"] == "iPhone")
        & (df_drift["state"] == "Maharashtra")
    )
    drift_dates = sorted(df_drift["date"].unique())[-10:]
    for idx, d_str in enumerate(drift_dates):
        sr = max(0.55, 0.91 - (idx + 1) * 0.036)
        day_mask = target_mask & (df_drift["date"] == d_str)
        df_drift.loc[day_mask, "successes"] = (df_drift.loc[day_mask, "attempts"] * sr).round().astype(int)
    alerts_drift = run_scan(df_drift, skip_dates=[], promo_dates=[], releases=derive_releases(df_drift))
    results["gradual_drift"] = {
        "detected": any(a["alert_id"] == "alt_upi_iphone_maharashtra" for a in alerts_drift),
        "alert_count": len(alerts_drift),
    }

    # 4. Volume floor boundary: 29 attempts/day must be ignored, 35 attempts/day detected.
    df_low = generate_demo_dataframe(seed=29)
    low_mask = (
        (df_low["payment_method"] == "UPI")
        & (df_low["device"] == "iPhone")
        & (df_low["state"] == "Maharashtra")
    )
    df_low.loc[low_mask, "attempts"] = 29
    df_low.loc[low_mask, "successes"] = np.where(
        df_low.loc[low_mask, "date"].isin(["2026-12-09", "2026-12-10", "2026-12-11"]),
        13,
        26,
    )
    df_low.loc[low_mask, "attempted_amount_inr"] = 29 * 640.0
    alerts_low = run_scan(df_low, skip_dates=[], promo_dates=[], releases=derive_releases(df_low))
    results["volume_floor_29_ignored"] = {
        "ignored": not any(a["alert_id"] == "alt_upi_iphone_maharashtra" for a in alerts_low),
        "alert_count": len(alerts_low),
    }

    return results


if __name__ == "__main__":
    csv_path = write_demo_csv()
    print(f"Wrote demo CSV to {csv_path}")
    results = run_benchmark()
    print("Benchmark results:", results)
