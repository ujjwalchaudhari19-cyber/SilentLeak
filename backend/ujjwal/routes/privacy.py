from fastapi import APIRouter

from ..auth import Owner
from ..db import Database, audit_metadata
from ..schemas import PrivacyStatus

router = APIRouter(tags=["privacy"])


@router.get("/privacy/status")
def privacy(owner: Owner, conn: Database) -> PrivacyStatus:
    return audit_metadata(conn)
