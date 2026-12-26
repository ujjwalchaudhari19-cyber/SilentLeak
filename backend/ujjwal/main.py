import os
import sqlite3
from contextlib import asynccontextmanager
from importlib.util import find_spec
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from dotenv import load_dotenv

from . import db
from .auth import load_secret
from .routes import alerts, auth, feedback, privacy, scan, tickets
from .schemas import ErrorResponse

load_dotenv(Path(__file__).resolve().parent / ".env", override=False)


class ApiCORS(CORSMiddleware):
    def preflight_response(self, request_headers):
        response = super().preflight_response(request_headers)
        if response.status_code < 400:
            return response
        return JSONResponse(
            {
                "error": {
                    "code": "CORS_DENIED",
                    "message": "Browser request is not allowed.",
                    "details": {},
                }
            },
            status_code=response.status_code,
            headers={
                k: v
                for k, v in response.headers.items()
                if k not in {"content-type", "content-length"}
            },
        )


def create_app(data_dir: Path | None = None, engine=None) -> FastAPI:
    folder = data_dir or Path(__file__).resolve().parent / ".local"

    @asynccontextmanager
    async def lifespan(app):
        folder.mkdir(parents=True, exist_ok=True)
        app.state.secret = load_secret(folder / "secret.key")
        app.state.db_path = folder / "silentleak.db"
        db.initialize(app.state.db_path)
        yield

    app = FastAPI(
        title="SilentLeak",
        lifespan=lifespan,
        responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
    )
    app.state.engine = engine
    app.state.engine_module = os.getenv("SILENTLEAK_ENGINE") or (
        "backend.shreeyash.engine"
        if find_spec("backend.shreeyash") and find_spec("backend.shreeyash.engine")
        else "backend.engine"
    )
    app.state.min_labels = max(1, int(os.getenv("SILENTLEAK_MIN_LABELS", "5")))
    origins = os.getenv(
        "SILENTLEAK_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173"
    )
    app.add_middleware(
        ApiCORS,
        allow_origins=[o.strip() for o in origins.split(",")],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type"],
    )

    @app.exception_handler(HTTPException)
    async def http_error(request: Request, exc: HTTPException):
        error = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {"code": "HTTP_ERROR", "message": str(exc.detail), "details": {}}
        )
        return JSONResponse(
            {"error": error}, status_code=exc.status_code, headers=exc.headers
        )

    @app.exception_handler(RequestValidationError)
    async def invalid(request: Request, exc: RequestValidationError):
        # Omit submitted input, including passwords and untrusted field values.
        return JSONResponse(
            {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "Invalid request fields.",
                    "details": {},
                }
            },
            status_code=422,
        )

    @app.exception_handler(sqlite3.OperationalError)
    async def unavailable(request: Request, exc: sqlite3.OperationalError):
        return JSONResponse(
            {
                "error": {
                    "code": "STORAGE_UNAVAILABLE",
                    "message": "Metadata storage is temporarily unavailable.",
                    "details": {},
                }
            },
            status_code=503,
        )

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        return JSONResponse(
            {
                "error": {
                    "code": "INTERNAL_ERROR",
                    "message": "Unable to complete request.",
                    "details": {},
                }
            },
            status_code=500,
        )

    for module in (auth, privacy, scan, alerts, feedback, tickets):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
