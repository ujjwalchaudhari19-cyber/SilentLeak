import json
import os
import sqlite3
from contextlib import asynccontextmanager
from importlib.util import find_spec
from pathlib import Path
from uuid import uuid4

import firebase_admin
from dotenv import load_dotenv
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from firebase_admin import credentials
from starlette.exceptions import HTTPException

from . import db, delivery, demo, incidents, insights
from .auth import FirebaseVerifier, load_secret, memberships
from .routes import alerts, auth, feedback, privacy, scan, tickets
from .scan_service import load_engine
from .schemas import ErrorResponse

if os.getenv("SILENTLEAK_ENV") != "production":
    _here = Path(__file__).resolve()
    load_dotenv(_here.parents[2] / ".env", override=False)
    load_dotenv(_here.parent / ".env", override=False)


def initialize_firebase(folder, production):
    project = os.getenv("FIREBASE_PROJECT_ID", "silentleak")
    raw_json = (
        os.getenv("SILENTLEAK_FIREBASE_CREDENTIALS_JSON")
        or os.getenv("FIREBASE_SERVICE_ACCOUNT_JSON")
        or ""
    ).strip()
    if raw_json:
        try:
            info = json.loads(raw_json)
        except json.JSONDecodeError as exc:
            raise RuntimeError("Firebase Admin credentials JSON is invalid.") from exc
        credential = credentials.Certificate(info)
    else:
        explicit = os.getenv("SILENTLEAK_FIREBASE_CREDENTIALS")
        candidates = (
            [Path(explicit)]
            if explicit
            else []
        ) + [
            Path("/run/secrets/firebase.json"),
            Path("/etc/secrets/firebase.json"),
            Path("/etc/secrets/firebase-service-account.json"),
            folder / "firebase-service-account.json",
        ]
        key = next((p for p in candidates if p.is_file()), None)
        if key is None:
            if production or explicit:
                raise RuntimeError("Firebase Admin credentials are missing.")
            return None
        credential = credentials.Certificate(str(key))
    if credential.project_id != project:
        raise RuntimeError("Firebase project mismatch.")
    return firebase_admin.initialize_app(
        credential, {"projectId": project, "httpTimeout": 10}, name=uuid4().hex
    )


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
    production = os.getenv("SILENTLEAK_ENV") == "production"
    folder = data_dir or Path(
        os.getenv("SILENTLEAK_DATA_DIR", Path(__file__).resolve().parent / ".local")
    )

    @asynccontextmanager
    async def lifespan(app):
        folder.mkdir(parents=True, exist_ok=True)
        if (folder / "silentleak.db").exists() and not (folder / "secret.key").exists():
            raise RuntimeError("Restore the secret.key paired with this database.")
        if production:
            if os.getenv("FIREBASE_AUTH_EMULATOR_HOST"):
                raise RuntimeError("Production requires live Firebase Authentication.")
            memberships("user_" + "0" * 32)
            app.state.engine = engine or load_engine(app.state.engine_module)
        firebase_app = initialize_firebase(folder, production)
        app.state.firebase_app = firebase_app
        app.state.firebase_verifier = FirebaseVerifier()
        try:
            app.state.secret = load_secret(folder / "secret.key")
            app.state.db_path = folder / "silentleak.db"
            db.initialize(app.state.db_path)
            yield
        finally:
            if firebase_app:
                firebase_admin.delete_app(firebase_app)

    app = FastAPI(
        title="SilentLeak",
        openapi_url=None if production else "/openapi.json",
        lifespan=lifespan,
        responses={"4XX": {"model": ErrorResponse}, "5XX": {"model": ErrorResponse}},
    )
    app.state.production = production
    app.state.engine = engine
    app.state.engine_module = os.getenv("SILENTLEAK_ENGINE") or (
        "backend.shreeyash.engine"
        if find_spec("backend.shreeyash") and find_spec("backend.shreeyash.engine")
        else "backend.engine"
    )
    app.state.min_labels = max(1, int(os.getenv("SILENTLEAK_MIN_LABELS", "5")))
    origins = os.getenv(
        "SILENTLEAK_ORIGINS",
        "" if production else "http://localhost:5173,http://127.0.0.1:5173",
    )
    app.add_middleware(
        ApiCORS,
        allow_origins=[o.strip() for o in origins.split(",") if o.strip()],
        allow_methods=["GET", "POST"],
        allow_headers=["Authorization", "Content-Type", "X-Workspace"],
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

    for module in (
        auth,
        privacy,
        scan,
        alerts,
        feedback,
        tickets,
        incidents,
        demo,
        insights,
        delivery,
    ):
        app.include_router(module.router, prefix="/api")
    return app


app = create_app()
