"""Grounded, owner-scoped explanations. No free text or third-party prompts."""

from datetime import date
from typing import Literal

from fastapi import APIRouter

from . import db
from .auth import Owner, Principal, memberships
from .errors import problem
from .incidents import Progress
from .schemas import Alert, Contract, Label

router = APIRouter(tags=["workspace"])


@router.get("/workspaces")
def workspaces(subject: Principal):
    return [{"id": subject, "name": "Personal", "role": "owner"}, *memberships(subject)]


class Question(Contract):
    alert_id: Label
    start: date
    topic: Literal[
        "impact",
        "why",
        "release",
        "history",
        "recovery",
        "priority",
        "engineering",
        "baseline",
    ]


@router.post("/ask")
def answer(q: Question, owner: Owner, conn: db.Database):
    key = (owner, q.alert_id, q.start.isoformat())
    row = conn.execute(
        "SELECT * FROM alerts WHERE owner=? AND alert_id=? AND start_date=?", key
    ).fetchone()
    if not row:
        raise problem(404, "NOT_FOUND", "Incident not found.")
    a = Alert.model_validate_json(row["summary"])
    p = Progress.model_validate_json(row["progress"])
    text = ""
    if q.topic == "impact":
        text = (
            f"Estimated daily loss is ₹{a.daily_loss_inr:,.0f}. The three-day estimate ranges "
            f"from ₹{a.est_loss_min_inr:,.0f} to ₹{a.est_loss_max_inr:,.0f}. Other windows can overlap."
        )
    elif q.topic == "why":
        text = (
            f"Success fell from {a.success_rate_before:g}% to {a.success_rate_after:g}% "
            f"({a.drop_pts:+g} percentage points, {a.drop_pct:+g}% relative change). "
            f"The drop passed the test on three consecutive days with {a.attempts} attempts per day on average."
        )
    elif q.topic == "release":
        text = (
            f"{a.release_hint} first appeared near the drop. Compare that version with earlier versions before attributing cause."
            if a.release_hint
            else "No release matched the start of the drop. Compare gateway responses across affected devices."
        )
    elif q.topic == "history":
        previous = conn.execute(
            """SELECT COUNT(*),MAX(start_date) FROM alerts
            WHERE owner=? AND alert_id=? AND date(start_date,'+2 days')<?""",
            key,
        ).fetchone()
        text = f"{previous[0]} earlier windows ended before this one for this exact segment."
        if previous[1]:
            text += f" The last started on {previous[1]}. Review verdicts in Incidents."
    elif q.topic == "recovery":
        text = (
            f"Last measured success was {p.rate:g}% through {p.checked_on}. Assessment: {p.recovery}."
            if p.checked_on
            else "No qualifying recovery measurement yet."
        )
        text += f" Stage: {p.stage}. Each of three post-fix days needs at least 30 attempts and {max(0, a.success_rate_before - 2):g}% success."
    elif q.topic == "priority":
        top = next((v for v in db.feed(conn, owner) if v.status == "open"), None)
        text = (
            f"The highest-ranked unreviewed alert is {top.slice}, rank {top.rank}, at ₹{top.daily_loss_inr:,.0f} per day."
            if top
            else "The latest scan has no unreviewed alerts."
        )
    elif q.topic == "baseline":
        text = (
            f"Typical sales were ₹{a.baseline_series.median:,.0f} versus ₹{a.baseline_series.actual:,.0f} observed. "
            "The median uses four prior matching weekdays, skipping low-volume and excluded dates."
        )
    else:
        text = (
            f"Compare payment errors for {a.slice} on {q.start} with unaffected segments. "
            "Check gateway declines, timeouts and callbacks. Verify release timing before rolling anything back."
        )
    return dict(
        answer=text,
        source="incident_metadata",
        slice=a.slice,
        start=q.start,
        topic=q.topic,
    )
