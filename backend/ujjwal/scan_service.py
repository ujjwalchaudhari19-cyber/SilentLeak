import csv
import gc
import importlib
from uuid import uuid4

import pandas as pd
from fastapi import HTTPException

from . import db, reranker
from .aggregates import COLUMNS, validate_csv
from .errors import problem
from .schemas import Alert, Replay, ScanResult, Validation


def load_engine(module):
    try:
        engine = importlib.import_module(module)
    except ImportError:
        raise problem(
            503,
            "ENGINE_UNAVAILABLE",
            "The scan engine or its dependencies are unavailable.",
        ) from None
    required = ("validate_and_load", "run_scan", "build_replay_frames")
    if not all(callable(getattr(engine, name, None)) for name in required):
        raise problem(
            503,
            "ENGINE_UNAVAILABLE",
            "The engine package is missing its scan functions.",
        )
    return engine


def releases(df):
    first = {}
    for version, when in zip(df["app_version"], df["date"]):
        day = pd.Timestamp(when).date()
        version = str(version)
        first[version] = min(first.get(version, day), day)
    start = min(first.values())
    return [
        {"app_version": v, "release_date": d.isoformat()}
        for v, d in sorted(first.items(), key=lambda item: (item[1], item[0]))
        if d > start
    ]


def scan(state, conn, owner, raw, promos):
    row_count = validate_csv(raw)
    engine = state.engine or load_engine(state.engine_module)
    df = None
    try:
        try:
            df, report = engine.validate_and_load(raw)
        except (ValueError, TypeError, csv.Error):
            raise problem(
                422, "VALIDATION_ERROR", "Check aggregate values and dates."
            ) from None
        if (
            not report["valid"]
            or report["errors"]
            or report["pii_detected"]
            or report["stripped_columns"]
            or df is None
            or df.empty
            or set(df.columns) != COLUMNS
            or not df.columns.is_unique
        ):
            raise problem(
                422,
                "VALIDATION_ERROR",
                "The engine rejected this aggregate CSV.",
                pii_detected=bool(report["pii_detected"]),
            )
        validation = Validation.model_validate(
            {k: report[k] for k in Validation.model_fields}
        )
        if validation.row_count != row_count or len(df) != row_count:
            raise ValueError("Inconsistent aggregate count")
        results = engine.run_scan(
            df,
            skip_dates=db.excluded(conn, owner),
            promo_dates=promos,
            releases=releases(df),
        )
        alerts = [Alert.model_validate(a) for a in results]
        # Build replay while the temporary frame still exists. Only derived series are persisted.
        replays = {}
        for a in alerts:
            replay = Replay.model_validate(engine.build_replay_frames(df, a.alert_id))
            if (
                replay.alert_id != a.alert_id
                or replay.daily_loss_inr != a.daily_loss_inr
                or a.alert_id in replays
            ):
                raise ValueError("Inconsistent alert")
            replays[a.alert_id] = replay
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - external engine errors may include CSV values
        raise problem(
            502, "ENGINE_ERROR", "The engine failed or returned incompatible results."
        ) from None
    finally:
        del df, raw
        gc.collect()
    scan_id = "scn_" + uuid4().hex
    with db.write(conn):
        reranker.rank(conn, owner, alerts, state.min_labels)
        db.store_feed(conn, owner, scan_id, alerts, replays)
    return ScanResult(
        scan_id=scan_id,
        validation=validation,
        alerts=alerts,
        zero_raw_data_retained=True,
    )
