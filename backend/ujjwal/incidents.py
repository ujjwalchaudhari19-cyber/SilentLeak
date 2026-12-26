"""Lifecycle metadata for a detected three-day payment window."""

from datetime import date, timedelta
from itertools import combinations
from typing import Literal

from fastapi import APIRouter


from . import db
from .auth import Owner
from .errors import problem
from .schemas import Alert, Contract, Label, Rate, Replay

router = APIRouter(tags=["incidents"])


class Progress(Contract):
    stage: Literal[
        "detected",
        "investigating",
        "confirmed",
        "monitoring",
        "resolved",
        "false_alarm",
    ] = "detected"
    fixed_on: date | None = None
    checked_on: date | None = None
    recovery: Literal[
        "pending", "insufficient", "partial", "degraded", "recovered", "regressed"
    ] = "pending"
    rate: Rate | None = None


class Incident(Contract):
    alert: Alert
    current: bool
    progress: Progress


class Change(Contract):
    alert_id: Label
    start: date
    action: Literal["investigate", "monitor", "reopen"]
    fixed_on: date | None = None


@router.get("/incidents")
def history(owner: Owner, conn: db.Database) -> list[Incident]:
    rows = conn.execute(
        "SELECT * FROM alerts WHERE owner=? ORDER BY start_date DESC,json_extract(summary,'$.rank'),alert_id", (owner,)
    )
    return [
        Incident(
            alert=Alert.model_validate_json(r["summary"]),
            current=bool(r["current"]),
            progress=Progress.model_validate_json(r["progress"]),
        )
        for r in rows
    ]


@router.get("/incidents/{start}/{alert_id}/replay")
def historical_replay(
    start: date, alert_id: str, owner: Owner, conn: db.Database
) -> Replay:
    row = conn.execute(
        "SELECT replay FROM alerts WHERE owner=? AND alert_id=? AND start_date=?",
        (owner, alert_id, start.isoformat()),
    ).fetchone()
    if not row:
        raise problem(404, "NOT_FOUND", "Incident not found.")
    return Replay.model_validate_json(row[0])


@router.post("/incidents")
def update(change: Change, owner: Owner, conn: db.Database) -> Progress:
    key = (owner, change.alert_id, change.start.isoformat())
    with db.write(conn):
        row = conn.execute(
            "SELECT * FROM alerts WHERE owner=? AND alert_id=? AND start_date=?", key
        ).fetchone()
        if not row:
            raise problem(404, "NOT_FOUND", "Incident not found.")
        alert = Alert.model_validate_json(row["summary"])
        old = Progress.model_validate_json(row["progress"])
        if change.action == "investigate" and old.stage == "detected":
            new = Progress(stage="investigating")
        elif (
            change.action == "monitor"
            and old.stage == "confirmed"
            and change.fixed_on
            and change.fixed_on >= alert.leak_dates[-1]
        ):
            new = Progress(stage="monitoring", fixed_on=change.fixed_on)
        elif change.action == "reopen" and old.stage in ("monitoring", "resolved"):
            new = Progress(stage="confirmed")
        else:
            raise problem(
                409,
                "INVALID_TRANSITION",
                "Check the incident state and deployment date.",
            )
        conn.execute(
            "UPDATE alerts SET progress=? WHERE owner=? AND alert_id=? AND start_date=?",
            (new.model_dump_json(), *key),
        )
        return new


def assess(df, alert, progress):
    """Check all three latest full days against the original baseline, after deployment."""
    end = date.fromisoformat(str(df["date"].max())[:10])
    if end <= (progress.checked_on or progress.fixed_on):
        return
    days = [(end - timedelta(days=i)).isoformat() for i in (2, 1, 0)]
    if date.fromisoformat(days[0]) <= progress.fixed_on:
        return
    recent = df[df.date.astype(str).isin(days)]
    dims = ("payment_method", "device", "state")
    # Tags follow scanner dimension order. Ambiguous labels cannot prove recovery.
    matches = []
    for keys in combinations(dims, len(alert.tags)):
        group = recent
        for key, value in zip(keys, alert.tags):
            group = group[group[key] == value]
        if not group.empty:
            matches.append(group)
    if len(matches) != 1:
        return
    totals = matches[0].groupby("date")[["attempts", "successes"]].sum()
    if len(totals) != 3 or totals.attempts.min() < 30:
        return
    rates = 100 * totals.successes / totals.attempts
    progress.checked_on = end
    progress.rate = round(
        float(100 * totals.successes.sum() / totals.attempts.sum()), 2
    )
    if rates.min() >= alert.success_rate_before - 2:
        progress.stage = "resolved"
        progress.recovery = "recovered"
    elif progress.stage == "resolved" and rates.max() < alert.success_rate_before - 2:
        progress.stage = "monitoring"
        progress.recovery = "regressed"
    elif progress.stage == "resolved":
        progress.recovery = "partial"
        progress.stage = "monitoring"
    else:
        progress.recovery = (
            "partial" if progress.rate > alert.success_rate_after + 2 else "degraded"
        )


def verify(conn, owner, df):
    rows = conn.execute(
        """SELECT * FROM alerts WHERE owner=?
        AND json_extract(progress,'$.stage') IN ('monitoring','resolved')""",
        (owner,),
    ).fetchall()
    for row in rows:
        p = Progress.model_validate_json(row["progress"])
        alert = Alert.model_validate_json(row["summary"])
        assess(df, alert, p)
        if p.checked_on is None:
            p.recovery = "insufficient"
        conn.execute(
            "UPDATE alerts SET progress=? WHERE owner=? AND alert_id=? AND start_date=?",
            (p.model_dump_json(), owner, row["alert_id"], row["start_date"]),
        )
