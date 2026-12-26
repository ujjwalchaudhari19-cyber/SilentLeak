import json
from datetime import date

from fastapi import APIRouter, Request
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from ..auth import Owner
from ..db import Database
from ..errors import problem
from ..scan_service import scan
from ..schemas import ScanResult

router = APIRouter(tags=["scan"])
MAX_BODY = 10 * 1024 * 1024


class MemoryForm(MultiPartParser):
    # Bound the whole request below the multipart spool threshold, even for chunked uploads.
    spool_max_size = MAX_BODY + 1
    max_file_size = MAX_BODY + 1


async def limited_stream(request):
    size = 0
    async for part in request.stream():
        size += len(part)
        if size > MAX_BODY:
            raise problem(413, "FILE_TOO_LARGE", "Scan requests are limited to 10 MiB.")
        yield part


def promo_dates(value):
    try:
        values = json.loads(value)
        if not isinstance(values, list) or any(
            not isinstance(v, str) or date.fromisoformat(v).isoformat() != v
            for v in values
        ):
            raise ValueError
        return values
    except (ValueError, TypeError):
        raise problem(
            422,
            "VALIDATION_ERROR",
            "promo_dates must be a JSON array of YYYY-MM-DD dates.",
        ) from None


multipart = {
    "requestBody": {
        "required": True,
        "content": {
            "multipart/form-data": {
                "schema": {
                    "type": "object",
                    "required": ["file"],
                    "properties": {
                        "file": {"type": "string", "format": "binary"},
                        "promo_dates": {"type": "string", "example": '["2026-11-01"]'},
                    },
                }
            }
        },
    }
}


@router.post("/scan", openapi_extra=multipart, response_model_exclude_unset=True)
async def upload(request: Request, owner: Owner, conn: Database) -> ScanResult:
    if (
        request.headers.get("content-type", "").split(";")[0].lower()
        != "multipart/form-data"
    ):
        raise problem(415, "VALIDATION_ERROR", "Expected a multipart CSV upload.")
    try:
        form = await MemoryForm(
            request.headers, limited_stream(request), max_files=1, max_fields=1
        ).parse()
    except (MultiPartException, ValueError, KeyError):
        raise problem(422, "VALIDATION_ERROR", "Invalid multipart form.") from None
    try:
        file = form.get("file")
        if (
            set(form) - {"file", "promo_dates"}
            or not isinstance(file, UploadFile)
            or (file.content_type or "").split(";")[0].strip().lower() != "text/csv"
            or len(form.getlist("file")) != 1
        ):
            raise problem(
                422, "VALIDATION_ERROR", "Supply a text/csv file in the file field."
            )
        promos = promo_dates(form.get("promo_dates", "[]"))
        return await run_in_threadpool(
            scan, request.app.state, conn, owner, await file.read(), promos
        )
    finally:
        await form.close()
