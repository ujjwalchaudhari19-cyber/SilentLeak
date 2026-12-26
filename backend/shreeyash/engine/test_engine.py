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
    assert bl["baseline_method"] == "same_weekday_median"
    assert bl["adaptive_lower_sr"] <= bl["baseline_sr"] <= bl["adaptive_upper_sr"]
    assert bl["dispersion_sr"] >= 0.0
    assert 0.0 <= bl["ewma_sr"] <= 1.0


def test_phase2_intelligence_attached_to_demo_alert() -> None:
    df = generate_demo_dataframe()
    releases = derive_releases(df)
    alerts = run_scan(df, skip_dates=[], promo_dates=[], releases=releases)
    assert len(alerts) == 1
    intel = alerts[0]["intelligence"]

    conf = intel["confidence"]
    assert 0 <= conf["score"] <= 100
    assert conf["label"] == "high"
    assert conf["statistical_strength"] > 0
    assert conf["sample_size_adequacy"] > 0

    fc = intel["forecast"]
    assert fc["projected_7d_loss_inr"] == alerts[0]["daily_loss_inr"] * 7
    assert fc["projected_30d_loss_inr"] == alerts[0]["daily_loss_inr"] * 30
    assert fc["forecast_7d_low_inr"] <= fc["projected_7d_loss_inr"] <= fc["forecast_7d_high_inr"]
    assert fc["trend"] in {"accelerating", "steady", "easing"}

    corr = intel["correlation"]
    assert corr["primary_correlator"] == "app_version"
    assert corr["app_version_shift"] == "4.1 -> 4.2"
    assert isinstance(corr["sibling_drop_pts"], dict)

    seas = intel["seasonality"]
    assert 0.0 <= seas["weekly_cycle_strength"] <= 1.0
    assert isinstance(seas["detected_spike_dates"], list)

    bmeta = intel["baseline_meta"]
    assert bmeta["method"] == "same_weekday_median"
    assert bmeta["valid_comparison_days"] >= 4

    assert intel["group_id"].startswith("grp_")
    assert intel["group_size"] == 1
    assert intel["related_alert_ids"] == []


def test_phase2_seasonality_spike_detection() -> None:
    from backend.shreeyash.engine.intelligence import analyze_seasonality

    df = generate_demo_dataframe()
    spike_date = "2026-11-25"
    df.loc[df["date"] == spike_date, "attempts"] *= 3
    df.loc[df["date"] == spike_date, "successes"] *= 3
    df.loc[df["date"] == spike_date, "attempted_amount_inr"] *= 3

    seas = analyze_seasonality(df)
    assert spike_date in seas["detected_spike_dates"]


def test_phase2_alert_grouping() -> None:
    from backend.shreeyash.engine.intelligence import group_related_alerts

    alerts = [
        {
            "alert_id": "alt_upi_iphone_maharashtra",
            "tags": ["UPI", "iPhone", "Maharashtra"],
            "leak_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
            "release_hint": "App v4.2",
        },
        {
            "alert_id": "alt_upi_iphone_karnataka",
            "tags": ["UPI", "iPhone", "Karnataka"],
            "leak_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
            "release_hint": "App v4.2",
        },
        {
            "alert_id": "alt_card_desktop_delhi",
            "tags": ["Card", "Desktop", "Delhi"],
            "leak_dates": ["2026-11-01", "2026-11-02", "2026-11-03"],
            "release_hint": None,
        },
    ]
    grouped = group_related_alerts(alerts)
    assert grouped[0]["intelligence"]["group_id"] == grouped[1]["intelligence"]["group_id"]
    assert grouped[0]["intelligence"]["group_size"] == 2
    assert grouped[0]["intelligence"]["related_alert_ids"] == ["alt_upi_iphone_karnataka"]
    assert grouped[2]["intelligence"]["group_id"] != grouped[0]["intelligence"]["group_id"]
    assert grouped[2]["intelligence"]["group_size"] == 1


def test_phase2_automatic_recovery_detection() -> None:
    from backend.shreeyash.engine.intelligence import detect_recovery

    df = generate_demo_dataframe(days=35, end_date="2026-12-14")
    # Simulate a fix deployed on 2026-12-11 and full recovery for 2026-12-12..14.
    leak_mask = (
        (df["payment_method"] == "UPI")
        & (df["device"] == "iPhone")
        & (df["state"] == "Maharashtra")
        & (df["date"].isin(["2026-12-09", "2026-12-10", "2026-12-11"]))
    )
    df.loc[leak_mask, "successes"] = (df.loc[leak_mask, "attempts"] * 0.47).round().astype(int)

    rec_mask = (
        (df["payment_method"] == "UPI")
        & (df["device"] == "iPhone")
        & (df["state"] == "Maharashtra")
        & (df["date"].isin(["2026-12-12", "2026-12-13", "2026-12-14"]))
    )
    df.loc[rec_mask, "successes"] = (df.loc[rec_mask, "attempts"] * 0.91).round().astype(int)

    alert = {
        "alert_id": "alt_upi_iphone_maharashtra",
        "tags": ["UPI", "iPhone", "Maharashtra"],
        "success_rate_before": 91.0,
        "success_rate_after": 47.0,
        "daily_loss_inr": 40000,
        "leak_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
    }
    res = detect_recovery(df, alert, fixed_on="2026-12-11")
    assert res["status"] == "recovered"
    assert res["estimated_recovered_daily_inr"] == 40000
    assert res["days_checked"] == 3
    assert res["recovered_rate"] >= 89.0


def test_phase2_schema_accepts_enriched_alert() -> None:
    from backend.ujjwal.schemas import Alert

    df = generate_demo_dataframe()
    alerts = run_scan(df, skip_dates=[], promo_dates=[], releases=derive_releases(df))
    parsed = Alert.model_validate(alerts[0])
    assert parsed.intelligence is not None
    assert parsed.intelligence.confidence.score >= 80
    assert parsed.intelligence.correlation.primary_correlator == "app_version"
