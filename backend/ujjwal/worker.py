"""Opt-in operator process. Never pass credentials on the command line."""

import argparse
import os
import time
from datetime import date, timedelta

import httpx

from backend.shreeyash.engine.ingestion import fetch_postgres_aggregates


def collect(dsn, end):
    frame, report = fetch_postgres_aggregates(
        dsn, (end - timedelta(days=62)).isoformat(), end.isoformat()
    )
    if (
        not report["valid"]
        or report["errors"]
        or report["pii_detected"]
        or report["stripped_columns"]
        or frame.empty
        or str(frame.date.max()) != end.isoformat()
    ):
        raise ValueError("Missing or invalid daily aggregates")
    return frame.to_csv(index=False).encode()


def once(client, demo=False):
    if demo:
        auth = client.post("/api/auth/guest", json={})
    elif os.getenv("SILENTLEAK_FIREBASE_API_KEY"):
        auth = client.post(
            "https://identitytoolkit.googleapis.com/v1/accounts:signInWithPassword",
            params={"key": os.environ["SILENTLEAK_FIREBASE_API_KEY"]},
            json={
                "email": os.environ["SILENTLEAK_SCAN_EMAIL"],
                "password": os.environ["SILENTLEAK_SCAN_PASSWORD"],
                "returnSecureToken": True,
            },
        )
    else:
        auth = client.post(
            "/api/auth/login",
            json={
                "email": os.environ["SILENTLEAK_SCAN_EMAIL"],
                "password": os.environ["SILENTLEAK_SCAN_PASSWORD"],
            },
        )
    session = auth.raise_for_status().json()
    token = session["idToken"] if "idToken" in session else session["access_token"]
    headers = {"Authorization": "Bearer " + token}
    if demo:
        response = client.post("/api/demo/release", headers=headers)
    else:
        raw = collect(
            os.environ["SILENTLEAK_STORE_DSN"], date.today() - timedelta(days=1)
        )
        files = {"file": ("store.csv", raw, "text/csv")}
        quality = (
            client.post("/api/validate", files=files, headers=headers)
            .raise_for_status()
            .json()
        )
        if not quality["consecutive"] or quality["days"] < 31:
            raise ValueError("Insufficient coverage")
        response = client.post("/api/scan", files=files, headers=headers)
    return len(response.raise_for_status().json()["alerts"])


def main():
    parser = argparse.ArgumentParser(
        description="Scan yesterday's payment aggregates using a local API."
    )
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--hours", type=int, choices=range(1, 169), metavar="1..168")
    options = parser.parse_args()
    with httpx.Client(
        base_url=f"http://127.0.0.1:{options.port}", timeout=120, trust_env=False
    ) as client:
        while True:
            for attempt in range(3):
                try:
                    count = once(client, options.demo)
                    print(f"Scan completed - {count} alerts", flush=True)
                    break
                except Exception as exc:  # noqa: BLE001 - worker boundary redacts provider errors
                    # Avoid leaking credentials, CSV values or database hostnames into logs.
                    print(f"Scan failed ({type(exc).__name__})", flush=True)
                    if attempt == 2 or isinstance(
                        exc, (KeyError, ValueError, httpx.HTTPStatusError)
                    ):
                        if not options.hours:
                            raise SystemExit(1) from None
                        break
                    time.sleep(5 * (attempt + 1))
            if not options.hours:
                return
            time.sleep(3600 * options.hours)


if __name__ == "__main__":
    main()
