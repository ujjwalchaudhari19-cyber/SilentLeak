"""Serve the built client and API from one origin behind an HTTPS proxy."""

import os
import re
import sqlite3
import time
from contextlib import closing
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .errors import problem
from .main import app
from .observability import configure_logging, init_sentry

logger = configure_logging()
init_sentry()

if not app.state.production:
    raise RuntimeError("Set SILENTLEAK_ENV=production.")

dist = Path(os.getenv("SILENTLEAK_DIST", "frontend/dist")).resolve()
if not (dist / "index.html").is_file():
    raise RuntimeError("Build the frontend before starting the production server.")

project = os.getenv("FIREBASE_PROJECT_ID", "silentleak")
auth_domain = os.getenv("FIREBASE_AUTH_DOMAIN", f"{project}.firebaseapp.com")
if not re.fullmatch(r"[a-zA-Z0-9-]+(?:\.[a-zA-Z0-9-]+)+", auth_domain):
    raise RuntimeError("FIREBASE_AUTH_DOMAIN must be a hostname.")


@app.middleware("http")
async def response_headers(request: Request, call_next):
    if request.method == "POST" and request.url.path not in (
        "/api/scan",
        "/api/validate",
    ):
        size = request.headers.get("content-length")
        if size is None or not size.isdecimal() or int(size) > 65536:
            return JSONResponse(
                {
                    "error": {
                        "code": "INVALID_BODY_SIZE",
                        "message": "Use a request body up to 64 KiB.",
                        "details": {},
                    }
                },
                status_code=413 if size else 411,
                headers={"Cache-Control": "no-store"},
            )
    started = time.perf_counter()
    response = await call_next(request)
    duration_ms = int(round((time.perf_counter() - started) * 1000.0))
    logger.info(
        "http_request",
        extra={
            "structured": {
                "method": request.method,
                "path": request.url.path,
                "status_code": response.status_code,
                "duration_ms": duration_ms,
            }
        },
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
        "script-src-elem 'self' https://apis.google.com; "
        f"frame-src https://{auth_domain}; "
        "connect-src 'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com; "
        "img-src 'self' data:; object-src 'none'; frame-ancestors 'none'; "
        "base-uri 'self'; form-action 'self'"
    )
    if request.url.path.startswith("/assets/") and response.status_code == 200:
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/healthz", include_in_schema=False)
def health():
    try:
        with closing(
            sqlite3.connect(app.state.db_path.resolve().as_uri() + "?mode=ro", uri=True)
        ) as conn:
            db.check_schema(conn)
    except sqlite3.Error:
        raise problem(
            503, "STORAGE_UNAVAILABLE", "Metadata storage is unavailable."
        ) from None
    return {"status": "ok"}


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(dist / "index.html")


@app.get("/engine-sample.csv", include_in_schema=False)
def sample():
    return FileResponse(dist / "engine-sample.csv", media_type="text/csv")


@app.get("/payment-failed.jpg", include_in_schema=False)
def image():
    return FileResponse(dist / "payment-failed.jpg")


@app.get("/auth-payment-chip.jpg", include_in_schema=False)
def auth_image():
    return FileResponse(dist / "auth-payment-chip.jpg")


@app.get("/silentleak-mark.png", include_in_schema=False)
def logo_mark():
    return FileResponse(dist / "silentleak-mark.png", media_type="image/png")


@app.get("/silentleak-logo.jpg", include_in_schema=False)
def logo_full():
    return FileResponse(dist / "silentleak-logo.jpg", media_type="image/jpeg")


app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
