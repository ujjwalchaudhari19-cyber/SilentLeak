from io import BytesIO
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

from ..main import create_app

DATES = ["2026-12-09", "2026-12-10", "2026-12-11"]
CSV = (Path(__file__).parent / "fixtures" / "demo_payments.csv").read_bytes()


def alert(identifier="upi", loss=40000, method="UPI"):
    tags = [method, "iPhone", "Maharashtra"]
    return {
        "alert_id": identifier,
        "rank": 1,
        "status": "open",
        "severity": "P1",
        "slice": " × ".join(tags),
        "tags": tags,
        "attempts": 142,
        "success_rate_before": 91,
        "success_rate_after": 47,
        "drop_pts": -44,
        "drop_pct": -48,
        "daily_loss_inr": loss,
        "est_loss_min_inr": 100000,
        "est_loss_max_inr": 140000,
        "trigger": "App v4.2",
        "release_hint": "App v4.2",
        "leak_start_day": 9,
        "detected_day": 11,
        "leak_dates": DATES,
        "adtributor_tree": [
            {"group": "All UPI", "drop_pct": -4, "status": "suppressed"}
        ],
        "baseline_series": {
            "wk_minus_4": 81400,
            "wk_minus_3": 84100,
            "wk_minus_2": 82000,
            "wk_minus_1": 83300,
            "median": 82700,
            "actual": 42700,
        },
        "storewide_daily_series": [
            {
                "date": DATES[0],
                "sales_inr": 1000000,
                "normal_min_inr": 950000,
                "normal_max_inr": 1050000,
            }
        ],
        "slice_daily_series": [
            {"date": DATES[0], "success_rate": 47, "attempts": 142, "successes": 67}
        ],
    }


class Engine:
    """Test double only. No detection results are synthesized by the API."""

    def __init__(self):
        self.items = [alert()]
        self.calls = []

    def validate_and_load(self, raw):
        df = pd.read_csv(BytesIO(raw))
        return df, {
            "valid": True,
            "row_count": len(df),
            "pii_detected": False,
            "stripped_columns": [],
            "errors": [],
        }

    def run_scan(self, df, skip_dates, promo_dates, releases):
        self.calls.append((skip_dates, promo_dates, releases))
        return self.items

    def build_replay_frames(self, df, alert_id):
        loss = next(
            a["daily_loss_inr"] for a in self.items if a["alert_id"] == alert_id
        )
        return {
            "alert_id": alert_id,
            "silent_leak_day": 3,
            "basic_alert_day": 21,
            "daily_loss_inr": loss,
            "saved_inr": 18 * loss,
            "saved_pct": 86,
            "days": [
                {
                    "day": d,
                    "daily_loss_inr": loss,
                    "cumulative_loss_inr": d * loss,
                    "saved_inr": max(0, d - 3) * loss,
                    "is_projected": d > 3,
                }
                for d in range(1, 22)
            ],
        }


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.delenv("GROQ_API_KEY", raising=False)
    monkeypatch.setenv("SILENTLEAK_MIN_LABELS", "5")
    with TestClient(create_app(tmp_path, Engine())) as client:
        yield client


@pytest.fixture
def guest(api):
    token = api.post("/api/auth/guest", json={}).json()["access_token"]
    api.headers["Authorization"] = "Bearer " + token
    return api


def upload(client, raw=CSV, dates="[]"):
    return client.post(
        "/api/scan",
        files={"file": ("store.csv", raw, "text/csv")},
        data={"promo_dates": dates},
    )


def vote(client, identifier="upi", verdict="real_leak"):
    return client.post(
        "/api/feedback", json={"alert_id": identifier, "verdict": verdict}
    )
