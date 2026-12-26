"""Unit and integration tests for backend/engine/."""

from __future__ import annotations

import time

import pandas as pd
import pytest

from backend.shreeyash.engine import build_replay_frames, run_scan, validate_and_load
from backend.shreeyash.engine.baseline import compute_same_weekday_baseline
from backend.shreeyash.engine.benchmark import generate_demo_dataframe, run_benchmark
from backend.shreeyash.engine.ingestion import derive_releases


def test_pii_stripping_and_validation() -> None:
    df = generate_demo_dataframe()
    df["customer_email"] = "alice@example.com"
    df["order_id"] = "ORD-12345"
    csv_bytes = df.to_csv(index=False).encode("utf-8")

    cleaned_df, report = validate_and_load(csv_bytes)
    assert report["valid"] is True
    assert report["pii_detected"] is True
    assert set(report["stripped_columns"]) == {"customer_email", "order_id"}
    assert "customer_email" not in cleaned_df.columns
    assert "order_id" not in cleaned_df.columns
    assert report["row_count"] == len(df)


def test_demo_scan_single_root_cause_and_speed() -> None:
    df = generate_demo_dataframe()
    daily_sales = (
        df.assign(
            sales_inr=df["attempted_amount_inr"]
            * df["successes"]
            / df["attempts"]
        )
        .groupby("date")["sales_inr"]
        .sum()
    )
    assert daily_sales.between(950_000, 1_050_000).all()
    csv_bytes = df.to_csv(index=False).encode("utf-8")
    cleaned_df, report = validate_and_load(csv_bytes)
    assert report["valid"] is True
    assert report["pii_detected"] is False

    releases = derive_releases(cleaned_df)
    assert releases == [{"app_version": "4.2", "release_date": "2026-12-09"}]

    t0 = time.perf_counter()
    alerts = run_scan(cleaned_df, skip_dates=[], promo_dates=[], releases=releases)
    elapsed = time.perf_counter() - t0

    assert elapsed < 2.0
    assert len(alerts) == 1

    alert = alerts[0]
    assert alert["alert_id"] == "alt_upi_iphone_maharashtra"
    assert alert["rank"] == 1
    assert alert["severity"] == "P1"
    assert alert["slice"] == "UPI × iPhone × Maharashtra"
    assert alert["tags"] == ["UPI", "iPhone", "Maharashtra"]
    assert alert["attempts"] == 142
    assert alert["trigger"] == "App v4.2"
    assert alert["release_hint"] == "App v4.2"
    assert alert["leak_dates"] == ["2026-12-09", "2026-12-10", "2026-12-11"]
    assert 38000 <= alert["daily_loss_inr"] <= 42000
    assert alert["est_loss_min_inr"] < alert["est_loss_max_inr"]

    tree_statuses = [node["status"] for node in alert["adtributor_tree"]]
    assert tree_statuses[-1] == "root_cause"
    assert all(s == "suppressed" for s in tree_statuses[:-1])


def test_skip_dates_mask_only_historical_weeks() -> None:
    df = generate_demo_dataframe()
    releases = derive_releases(df)
    # Passing active leak dates in skip_dates must NOT mask the 3-day test window.
    alerts = run_scan(
        df,
        skip_dates=["2026-12-09", "2026-12-10", "2026-12-11"],
        promo_dates=["2026-11-18"],
        releases=releases,
    )
    assert len(alerts) == 1
    assert alerts[0]["alert_id"] == "alt_upi_iphone_maharashtra"


def test_build_replay_frames() -> None:
    df = generate_demo_dataframe()
    replay = build_replay_frames(df, "alt_upi_iphone_maharashtra")

    assert replay["alert_id"] == "alt_upi_iphone_maharashtra"
    assert replay["silent_leak_day"] == 3
    assert replay["basic_alert_day"] == 21
    assert len(replay["days"]) == 21
    assert replay["days"][2]["is_projected"] is False
    assert replay["days"][3]["is_projected"] is True
    assert replay["saved_pct"] == 86

    with pytest.raises(ValueError):
        build_replay_frames(df, "alt_nonexistent")


def test_benchmark_50_datasets() -> None:
    results = run_benchmark(num_datasets=50)
    assert results["datasets_evaluated"] == 50
    assert results["slow_sunday_decoys_ignored"] == 25
    assert results["eligible_leaks_detected"] >= 18
    assert results["unrelated_alerts_per_dataset"] <= 0.5


def test_promo_date_excluded_and_replaced_by_earlier_sunday() -> None:
    sundays = [
        ("2026-11-15", 200, 176, 180000.0),  # Wk -5 (valid replacement)
        ("2026-11-22", 200, 176, 180000.0),  # Wk -4
        ("2026-11-29", 200, 176, 180000.0),  # Wk -3
        ("2026-12-06", 320, 282, 288000.0),  # Wk -2 (promo spike)
        ("2026-12-13", 200, 176, 180000.0),  # Wk -1
        ("2026-12-20", 160, 83, 144000.0),   # Target Sunday
    ]
    daily_slice = pd.DataFrame(
        [
            {
                "date": d,
                "attempts": att,
                "successes": succ,
                "attempted_amount_inr": amt,
            }
            for d, att, succ, amt in sundays
        ]
    ).set_index("date")

    bl = compute_same_weekday_baseline(
        daily_slice,
        target_date="2026-12-20",
        excluded_dates={"2026-12-06"},
    )
    assert bl is not None
    assert "2026-12-06" not in bl["comparison_dates"]
    assert bl["comparison_dates"] == [
        "2026-11-15",
        "2026-11-22",
        "2026-11-29",
        "2026-12-13",
    ]
    assert bl["weekly_revs"] == {
        "wk_minus_4": 158400,
        "wk_minus_3": 158400,
        "wk_minus_2": 158400,
        "wk_minus_1": 158400,
    }
