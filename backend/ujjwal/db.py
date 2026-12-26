import json
import re
import sqlite3
from contextlib import closing, contextmanager
from datetime import date
from math import isfinite
from typing import Annotated

from fastapi import Depends, Request

from .errors import problem
from .schemas import Alert, PrivacyStatus, Replay, safe_label

# Keep only the latest feed per principal. Labels survive replacement of the feed.
SCHEMA = {
    "users": "id TEXT PRIMARY KEY, login_digest TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL",
    "alerts": """owner TEXT, alert_id TEXT, scan_id TEXT NOT NULL,
        summary TEXT NOT NULL, replay TEXT NOT NULL, PRIMARY KEY(owner,alert_id)""",
    "feedback_weights": """owner TEXT, alert_id TEXT, start_date TEXT,
        verdict TEXT NOT NULL CHECK(verdict IN ('real_leak','false_alarm')),
        features TEXT NOT NULL, PRIMARY KEY(owner,alert_id,start_date)""",
    "leak_date_masks": """owner TEXT, alert_id TEXT, start_date TEXT, day TEXT,
        PRIMARY KEY(owner,alert_id,start_date,day)""",
}


def initialize(path):
    with closing(sqlite3.connect(path)) as conn, conn:
        for name, fields in SCHEMA.items():
            conn.execute(f"CREATE TABLE IF NOT EXISTS {name} ({fields})")
        check_schema(conn)


def check_schema(conn):
    tables = dict(conn.execute("SELECT name,sql FROM sqlite_master WHERE type='table'"))
    expected = {
        name: f"CREATE TABLE {name} ({fields})" for name, fields in SCHEMA.items()
    }
    if tables != expected:
        raise problem(503, "PRIVACY_CHECK_FAILED", "Unexpected metadata schema.")
    return list(tables)


def check_features(data):
    fields = json.loads(data)
    numeric = {"loss", "volume", "drop"}
    if not isinstance(fields, dict) or not (numeric | {"severity"}) <= fields.keys():
        raise ValueError
    if fields["severity"] not in ("P1", "P2", "P3") or not all(
        isfinite(fields[k]) for k in numeric
    ):
        raise ValueError
    for key in fields.keys() - numeric - {"severity"}:
        if not key.startswith("tag:") or fields[key] != 1:
            raise ValueError
        safe_label(key[4:])


def audit_metadata(conn):
    """Verify stored payloads as well as columns before reporting zero raw rows."""
    with conn:
        conn.execute("BEGIN")
        tables = check_schema(conn)
        try:
            for uid, digest, hashed in conn.execute("SELECT * FROM users"):
                if (
                    not re.fullmatch(r"user_[0-9a-f]{32}", uid)
                    or not re.fullmatch(r"[0-9a-f]{64}", digest)
                    or not hashed.startswith("$argon2")
                ):
                    raise ValueError
            for owner, aid, sid, summary, frames in conn.execute(
                "SELECT * FROM alerts"
            ):
                alert = Alert.model_validate_json(summary)
                replay = Replay.model_validate_json(frames)
                if (
                    not re.fullmatch(r"scn_[0-9a-f]{32}", sid)
                    or alert.alert_id != aid
                    or replay.alert_id != aid
                    or alert.daily_loss_inr != replay.daily_loss_inr
                ):
                    raise ValueError
            for owner, aid, start, verdict, features in conn.execute(
                "SELECT * FROM feedback_weights"
            ):
                safe_label(aid)
                date.fromisoformat(start)
                check_features(features)
            for owner, aid, start, day in conn.execute("SELECT * FROM leak_date_masks"):
                safe_label(aid)
                if (date.fromisoformat(day) - date.fromisoformat(start)).days not in (
                    0,
                    1,
                    2,
                ):
                    raise ValueError
            for (owner,) in conn.execute(
                "SELECT owner FROM alerts UNION SELECT owner FROM feedback_weights UNION SELECT owner FROM leak_date_masks"
            ):
                if not re.fullmatch(r"(guest|user)_[0-9a-f]{32}", owner):
                    raise ValueError
        except (ValueError, TypeError, AttributeError, OverflowError, RecursionError):
            raise problem(
                503, "PRIVACY_CHECK_FAILED", "Unexpected stored metadata."
            ) from None
    return PrivacyStatus(
        zero_raw_data_retained=True,
        raw_order_rows=0,
        pii_columns_stored=0,
        stored_tables=tables,
    )


def database(request: Request):
    with closing(
        sqlite3.connect(request.app.state.db_path, check_same_thread=False, timeout=1.0)
    ) as conn:
        conn.row_factory = sqlite3.Row
        check_schema(conn)
        yield conn


Database = Annotated[sqlite3.Connection, Depends(database)]


@contextmanager
def write(conn):
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        yield


def excluded(conn, owner):
    return [
        r[0]
        for r in conn.execute(
            "SELECT DISTINCT day FROM leak_date_masks WHERE owner=? ORDER BY day",
            (owner,),
        )
    ]


def feed(conn, owner):
    rows = conn.execute("SELECT summary FROM alerts WHERE owner=?", (owner,))
    return sorted(
        (Alert.model_validate_json(row[0]) for row in rows), key=lambda a: a.rank
    )


def find(conn, owner, alert_id):
    row = conn.execute(
        "SELECT summary,replay FROM alerts WHERE owner=? AND alert_id=?",
        (owner, alert_id),
    ).fetchone()
    if not row:
        raise problem(404, "ALERT_NOT_FOUND", "Alert not found.")
    return row


def store_feed(conn, owner, scan_id, alerts, replays):
    conn.execute("DELETE FROM alerts WHERE owner=?", (owner,))
    conn.executemany(
        "INSERT INTO alerts VALUES(?,?,?,?,?)",
        [
            (
                owner,
                a.alert_id,
                scan_id,
                a.model_dump_json(exclude_unset=True),
                replays[a.alert_id].model_dump_json(),
            )
            for a in alerts
        ],
    )
