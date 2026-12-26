from fastapi import APIRouter

from .. import db
from ..auth import Owner
from ..schemas import Feed, Replay

router = APIRouter(tags=["alerts"])


@router.get("/alerts", response_model_exclude_unset=True)
def alerts(owner: Owner, conn: db.Database) -> Feed:
    with conn:
        conn.execute("BEGIN")
        return Feed(
            alerts=db.feed(conn, owner),
            excluded_dates=db.excluded(conn, owner),
            zero_raw_data_retained=True,
        )


@router.get("/replay/{alert_id}")
def replay(alert_id: str, owner: Owner, conn: db.Database) -> Replay:
    return Replay.model_validate_json(db.find(conn, owner, alert_id)["replay"])
