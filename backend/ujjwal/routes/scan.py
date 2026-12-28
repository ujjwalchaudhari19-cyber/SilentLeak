import csv
import json
import os
from contextlib import closing
from datetime import date
from io import StringIO

import psycopg2
from fastapi import APIRouter, Request
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    SecretStr,
    field_validator,
    model_validator,
)
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile
from starlette.formparsers import MultiPartException, MultiPartParser

from ..aggregates import validate_csv
from ..auth import Owner
from ..db import Database
from ..errors import problem
from ..scan_service import scan
from ..schemas import ScanResult

router = APIRouter(tags=["scan"])
MAX_BODY = 10 * 1024 * 1024


class DatabaseScan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    host: str = Field(min_length=1, max_length=253)
    port: int = Field(default=5432, ge=1, le=65535)
    database: str = Field(min_length=1, max_length=63)
    username: str = Field(min_length=1, max_length=63)
    password: SecretStr = Field(min_length=1, max_length=1024)
    start_date: date
    end_date: date

    @field_validator("host", "database", "username")
    @classmethod
    def no_controls(cls, value):
        if not value.isprintable() or any(c in value for c in "/\\"):
            raise ValueError("Invalid connection field.")
        return value.strip()

    @model_validator(mode="after")
    def interval(self):
        if (
            self.end_date <= self.start_date
            or (self.end_date - self.start_date).days > 180
        ):
            raise ValueError("Choose a range of 1 to 180 days.")
        return self


def read_database(data):
    allowed = {
        h.strip().casefold()
        for h in os.getenv("SILENTLEAK_DATABASE_HOSTS", "").split(",")
        if h.strip()
    }
    if not allowed or data.host.casefold() not in allowed:
        raise problem(
            403,
            "DATABASE_HOST_NOT_ALLOWED",
            "This database host is not enabled by the server.",
        )
    if data.end_date >= date.today():
        raise problem(422, "INVALID_DATE_RANGE", "Choose a range ending before today.")
    try:
        dsn = make_database_dsn(data)
        payload = fetch_database_csv(
            dsn, data.start_date.isoformat(), data.end_date.isoformat()
        )
        validate_csv(payload)
        return payload
    except (psycopg2.Error, ValueError, OSError, csv.Error, OverflowError):
        raise problem(
            422,
            "DATABASE_SCAN_FAILED",
            "Could not read a valid aggregate range. Check the host, read-only grant, payment_attempts table and date range.",
        ) from None


def make_database_dsn(data):
    return psycopg2.extensions.make_dsn(
        host=data.host,
        port=data.port,
        dbname=data.database,
        user=data.username,
        password=data.password.get_secret_value(),
        sslmode="verify-full"
        if os.getenv("SILENTLEAK_ENV") == "production"
        else "require",
        options="-c statement_timeout=30000 -c default_transaction_read_only=on",
        connect_timeout=8,
        application_name="SilentLeak-read-only-scan",
    )


def fetch_database_csv(dsn, start_date, end_date):
    from backend.shreeyash.engine.ingestion import READ_ONLY_POSTGRES_QUERY

    with closing(psycopg2.connect(dsn)) as connection, connection:
        connection.set_session(readonly=True, autocommit=False)
        payload = bytearray()
        with connection.cursor(name="payment_aggregates") as cursor:
            cursor.execute(
                READ_ONLY_POSTGRES_QUERY,
                {"start_date": start_date, "end_date": end_date},
            )
            chunk = StringIO()
            writer = csv.writer(chunk)
            while rows := cursor.fetchmany(1000):
                if not payload:
                    writer.writerow([column.name for column in cursor.description])
                writer.writerows(rows)
                payload.extend(chunk.getvalue().encode("utf-8"))
                if len(payload) > MAX_BODY:
                    raise problem(
                        413, "FILE_TOO_LARGE", "Reduce the date range to fit 10 MiB."
                    )
                chunk.seek(0)
                chunk.truncate()
        if not payload:
            raise problem(
                422, "EMPTY_DATABASE_RANGE", "No aggregate payment rows were returned."
            )
        return bytes(payload)


@router.post("/scan/database", response_model_exclude_unset=True)
async def scan_database(
    data: DatabaseScan, request: Request, owner: Owner, conn: Database
) -> ScanResult:
    if request.app.state.production and owner.startswith("guest_"):
        raise problem(403, "SIGN_IN_REQUIRED", "Sign in to connect a store database.")
    raw = await run_in_threadpool(read_database, data)
    return await run_in_threadpool(scan, request.app.state, conn, owner, raw, [])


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


async def read_upload(request: Request):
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
        return await file.read(), promos
    finally:
        await form.close()


@router.post("/scan", openapi_extra=multipart, response_model_exclude_unset=True)
async def upload(request: Request, owner: Owner, conn: Database) -> ScanResult:
    raw, promos = await read_upload(request)
    return await run_in_threadpool(scan, request.app.state, conn, owner, raw, promos)


@router.post("/validate", openapi_extra=multipart)
async def validate(request: Request, owner: Owner):
    raw, promos = await read_upload(request)
    return await run_in_threadpool(scan_quality, request.app.state, raw, promos)


def scan_quality(state, raw, promos):
    from datetime import timedelta

    from ..scan_service import load_engine

    count = validate_csv(raw)
    engine = state.engine or load_engine(state.engine_module)

    supplied = {
        date.fromisoformat(row["date"])
        for row in csv.DictReader(StringIO(raw.decode("utf-8-sig")))
    }
    missing = (max(supplied) - min(supplied)).days + 1 - len(supplied)
    if missing:
        raise problem(
            422,
            "MISSING_DATES",
            f"Missing {missing} calendar days. Supply consecutive dates before scanning.",
        )
    df, report = engine.validate_and_load(raw)
    if not report["valid"] or df is None or df.empty:
        raise problem(
            422, "VALIDATION_ERROR", "The engine rejected this payment export."
        )
    days = sorted({date.fromisoformat(str(d)[:10]) for d in df.date})
    coverage = (days[-1] - days[0]).days + 1
    return {
        "rows": count,
        "buckets": len(df),
        "duplicates": count - len(df),
        "start": days[0],
        "end": days[-1],
        "missing": coverage - len(days),
        "days": len(days),
        "promotions": len(set(promos)),
        "consecutive": len(days) >= 3 and days[-1] - days[-3] == timedelta(days=2),
        "low_volume": int((df.attempts < 30).sum()),
    }
