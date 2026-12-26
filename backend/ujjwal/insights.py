"""Grounded, owner-scoped explanations. No free text or third-party prompts."""

from datetime import date
import json
import os
from typing import Literal

import httpx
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


def _maybe_groq_rephrase(topic: str, base_text: str) -> tuple[str, str]:
    """Optionally polish grounded answer text with Groq without inventing numbers."""
    key = os.getenv("GROQ_API_KEY")
    if not key or os.getenv("SILENTLEAK_ASK_GROQ", "0").strip().lower() not in {"1", "true", "yes"}:
        return base_text, "incident_metadata"
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-20b")
    try:
        with httpx.Client(timeout=2.0) as client:
            resp = client.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers={"Authorization": "Bearer " + key},
                json={
                    "model": model,
                    "temperature": 0,
                    "max_completion_tokens": 180,
                    "messages": [
                        {
                            "role": "system",
                            "content": (
                                "Rephrase the provided payment incident summary in 2 clear sentences "
                                "for a business owner. Preserve every number exactly and do not invent "
                                "any new numbers, causes, or recommendations."
                            ),
                        },
                        {"role": "user", "content": json.dumps({"topic": topic, "summary": base_text})},
                    ],
                },
            )
            resp.raise_for_status()
            candidate = resp.json()["choices"][0]["message"]["content"].strip()
            if 15 <= len(candidate) <= 500 and candidate.isprintable():
                return candidate, "groq_grounded"
    except (httpx.HTTPError, OSError, KeyError, ValueError, TypeError):
        pass
    return base_text, "incident_metadata"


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
    answer_text, source = _maybe_groq_rephrase(q.topic, text)
    return dict(
        answer=answer_text,
        source=source,
        slice=a.slice,
        start=q.start,
        topic=q.topic,
    )
