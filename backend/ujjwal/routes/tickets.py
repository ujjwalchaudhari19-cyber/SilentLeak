from time import perf_counter
from typing import Annotated

from fastapi import APIRouter, Depends

from .. import db
from ..auth import Owner
from ..schemas import Alert, AlertRef, Ticket
from ..ticket_generator import draft

router = APIRouter(tags=["tickets"])


def lookup(data: AlertRef, owner: Owner, conn: db.Database) -> Alert:
    return Alert.model_validate_json(db.find(conn, owner, data.alert_id)["summary"])


async def start_clock() -> float:
    return perf_counter()


@router.post("/tickets/draft")
async def ticket(
    started: Annotated[float, Depends(start_clock)],
    alert: Annotated[Alert, Depends(lookup)],
) -> Ticket:
    return await draft(alert, started)
