"""Serve the built client and API from one origin behind an HTTPS proxy."""

import os
import sqlite3
from contextlib import closing
from pathlib import Path

from fastapi import Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db
from .errors import problem
from .main import app

if not app.state.production:
    raise RuntimeError("Set SILENTLEAK_ENV=production.")

dist = Path(os.getenv("SILENTLEAK_DIST", "frontend/dist")).resolve()
if not (dist / "index.html").is_file():
    raise RuntimeError("Build the frontend before starting the production server.")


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
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Referrer-Policy"] = "no-referrer"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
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


app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")
