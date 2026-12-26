"""Opt-in live Groq check. Run from the repository root with -B -m backend.ujjwal.tests.verify_groq."""

import getpass
import logging
import os
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx
from fastapi.testclient import TestClient

from ..main import create_app
from ..ticket_generator import DEFAULT_MODEL, logger
from .conftest import upload


def main():
    logger.setLevel(logging.INFO)
    logger.addHandler(logging.StreamHandler())
    key = os.getenv("GROQ_API_KEY")
    if not key:
        if not sys.stdin.isatty():
            raise SystemExit("Set GROQ_API_KEY or use an interactive terminal.")
        key = getpass.getpass("Groq key (hidden) ").strip()
    if not key:
        raise SystemExit("No key supplied.")
    try:
        response = httpx.get(
            "https://api.groq.com/openai/v1/models",
            headers={"Authorization": "Bearer " + key},
            timeout=8,
        )
        print("Model list HTTP", response.status_code)
        response.raise_for_status()
        available = {item["id"] for item in response.json()["data"]}
    except (httpx.HTTPError, ValueError, KeyError) as exc:
        raise SystemExit(f"Model lookup failed ({type(exc).__name__}).") from None

    model = os.getenv("GROQ_MODEL", DEFAULT_MODEL)
    if model not in available:
        print("Available model IDs", sorted(available))
        raise SystemExit(
            "Requested model unavailable. Set GROQ_MODEL to an enabled chat model."
        )
    print("Model", model)
    folder = Path(__file__).resolve().parents[1]
    with (
        TemporaryDirectory(dir=folder) as tmp,
        TestClient(create_app(Path(tmp))) as api,
    ):
        session = api.post("/api/auth/guest", json={}).json()
        api.headers["Authorization"] = "Bearer " + session["access_token"]
        demo = folder.parent / "shreeyash" / "engine" / "demo_data.csv"
        (alert,) = upload(api, demo.read_bytes()).raise_for_status().json()["alerts"]
        os.environ["GROQ_MODEL"] = model
        os.environ["GROQ_API_KEY"] = key
        try:
            start = time.perf_counter()
            result = api.post(
                "/api/tickets/draft", json={"alert_id": alert["alert_id"]}
            )
            elapsed = (time.perf_counter() - start) * 1000
        finally:
            os.environ.pop("GROQ_API_KEY", None)
        print("Draft HTTP", result.status_code)
        result.raise_for_status()
        data = result.json()
        print(
            "Source",
            data["source"],
            "API ms",
            data["latency_ms"],
            "round trip ms",
            round(elapsed),
        )
        if data["source"] != "groq":
            raise SystemExit("Local fallback returned. Live drafting unverified.")
        if elapsed > 3000 or data["latency_ms"] > 3000:
            raise SystemExit("Draft exceeded the response budget.")
        if not all(
            text in data["body"]
            for text in (
                f"₹{alert['daily_loss_inr']:,.0f}",
                "₹1.0L–₹1.4L",
                f"{alert['success_rate_before']:g}%",
                f"{alert['success_rate_after']:g}%",
            )
        ):
            raise SystemExit("Unexpected figures in ticket.")
        print("PASS: live draft, expected figures, within budget.")


if __name__ == "__main__":
    main()
