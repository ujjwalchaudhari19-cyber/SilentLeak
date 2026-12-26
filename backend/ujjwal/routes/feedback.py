import json
from datetime import date
from ..errors import problem

from fastapi import APIRouter, Request

from .. import db, reranker
from ..auth import Owner
from ..schemas import Alert, Feedback, FeedbackResult

router = APIRouter(tags=["feedback"])


@router.post("/feedback", response_model_exclude_unset=True)
def feedback(
    data: Feedback,
    request: Request,
    owner: Owner,
    conn: db.Database,
    start: date | None = None,
) -> FeedbackResult:
    with db.write(conn):
        if start is None:
            row = db.find(conn, owner, data.alert_id)
        else:
            row = conn.execute(
                "SELECT summary FROM alerts WHERE owner=? AND alert_id=? AND start_date=?",
                (owner, data.alert_id, start.isoformat()),
            ).fetchone()
            if not row:
                raise problem(404, "ALERT_NOT_FOUND", "Incident not found.")
        a = Alert.model_validate_json(row["summary"])
        key = (owner, a.alert_id, a.leak_dates[0].isoformat())
        conn.execute(
            """INSERT INTO feedback_weights VALUES(?,?,?,?,?)
          ON CONFLICT(owner,alert_id,start_date) DO UPDATE SET verdict=excluded.verdict,features=excluded.features""",
            (*key, data.verdict, json.dumps(reranker.features(a))),
        )
        # Remove only this incident's masks on correction. Other incidents may overlap.
        conn.execute(
            "DELETE FROM leak_date_masks WHERE owner=? AND alert_id=? AND start_date=?",
            key,
        )
        if data.verdict == "real_leak":
            conn.executemany(
                "INSERT INTO leak_date_masks VALUES(?,?,?,?)",
                [(*key, d.isoformat()) for d in a.leak_dates],
            )
        if a.status != (
            "confirmed_leak" if data.verdict == "real_leak" else "false_alarm"
        ):
            stage = "confirmed" if data.verdict == "real_leak" else "false_alarm"
            a.status = (
                "confirmed_leak" if data.verdict == "real_leak" else "false_alarm"
            )
            conn.execute(
                "UPDATE alerts SET progress=?,summary=? WHERE owner=? AND alert_id=? AND start_date=?",
                (
                    json.dumps({"stage": stage}),
                    a.model_dump_json(exclude_unset=True),
                    *key,
                ),
            )
        alerts = db.feed(conn, owner)
        mode = reranker.rank(conn, owner, alerts, request.app.state.min_labels)
        conn.executemany(
            "UPDATE alerts SET summary=? WHERE owner=? AND alert_id=? AND current=1",
            [
                (item.model_dump_json(exclude_unset=True), owner, item.alert_id)
                for item in alerts
            ],
        )
        return FeedbackResult(
            **data.model_dump(),
            ranking_mode=mode,
            excluded_dates=db.excluded(conn, owner),
            alerts=alerts,
        )
