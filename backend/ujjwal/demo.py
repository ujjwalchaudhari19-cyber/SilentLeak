"""Simulated read-only aggregate source. Only the packaged synthetic fixture is used."""

import csv
import io
from datetime import date, timedelta
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Request


from .auth import Owner
from .errors import problem
from .db import Database
from .scan_service import scan
from .schemas import ScanResult

router = APIRouter(tags=["demo"])
Scenario = Literal[
    "release",
    "healthy",
    "regional",
    "multiple",
    "low_volume",
    "gradual",
    "promotion",
    "recovery",
    "recurrence",
    "duplicate",
    "invalid",
    "method",
]


def fixture(scenario: Scenario):
    source = (
        Path(__file__).resolve().parents[1] / "shreeyash" / "engine" / "demo_data.csv"
    )
    with source.open(encoding="utf-8-sig", newline="") as f:
        header, *rows = csv.reader(f)
    days = sorted({r[0] for r in rows})
    extra = []
    for row in rows:
        day, method, device, state, _, attempts, successes, _ = row
        target = (method, device, state) == ("UPI", "iPhone", "Maharashtra")
        if day not in days[-3:]:
            continue
        if target and scenario in (
            "healthy",
            "regional",
            "promotion",
            "low_volume",
            "method",
        ):
            row[6] = str(round(int(attempts) * 0.91))
        # Keep the release change specific to the release and recovery stories.
        if scenario in ("regional", "method", "multiple", "gradual"):
            row[4] = "4.1"
        if (
            (scenario == "regional" and state == "Karnataka")
            or (scenario == "method" and method == "Card")
            or (scenario == "multiple" and device == "Android" and method == "Card")
        ):
            row[6] = str(round(int(attempts) * 0.42))
        if scenario == "promotion":
            row[5:] = [
                str(int(row[5]) * 2),
                str(int(row[6]) * 2),
                str(float(row[7]) * 2),
            ]
        if target and scenario == "gradual":
            row[6] = str(
                round(int(attempts) * [0.75, 0.60, 0.45][days[-3:].index(day)])
            )
        if target and scenario == "low_volume":
            row[5:] = ["8", "2", "5120"]
        if scenario in ("recovery", "recurrence"):
            for offset in ((3, 6) if scenario == "recurrence" else (3,)):
                copy = row.copy()
                copy[0] = (date.fromisoformat(day) + timedelta(days=offset)).isoformat()
                if target and offset == 3:
                    copy[6] = str(round(int(attempts) * 0.91))
                    copy[4] = "4.3"
                extra.append(copy)
    if scenario == "duplicate":
        # Repeat the exact bucket to exercise the engine's keep-first rule.
        extra.append(rows[0].copy())
    if scenario == "invalid":
        rows[-1][6] = str(int(rows[-1][5]) + 1)
    output = io.StringIO()
    csv.writer(output).writerows([header, *rows, *extra])
    return output.getvalue().encode()


@router.post("/demo/{scenario}", response_model_exclude_unset=True)
def simulate(
    scenario: Scenario, request: Request, owner: Owner, conn: Database
) -> ScanResult:
    if not owner.startswith("guest_"):
        raise problem(403, "DEMO_ONLY", "Use an isolated guest session for demo data.")
    return scan(request.app.state, conn, owner, fixture(scenario), [])
