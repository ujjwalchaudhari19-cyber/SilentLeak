import csv
import gc
import importlib
from uuid import uuid4

import pandas as pd
from fastapi import HTTPException

from . import db, reranker, incidents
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


def build_replays(engine, df, alerts, excluded):
    """Keep the replay builder's second scan on the same historical baseline."""
    if not alerts:
        return {}
    # build_replay_frames only accepts a frame and an ID. It runs a fresh
    # scan without masks, so remove excluded history but keep all test days.
    if excluded:
        window_start = alerts[0].leak_dates[0].isoformat()
        masked = {day for day in excluded if day < window_start}
        if masked:
            df = df.loc[~df["date"].isin(masked)]
    replays = {}
    for alert in alerts:
        replay = Replay.model_validate(engine.build_replay_frames(df, alert.alert_id))
        if (
            replay.alert_id != alert.alert_id
            or replay.daily_loss_inr != alert.daily_loss_inr
            or alert.alert_id in replays
        ):
            raise ValueError("Inconsistent alert")
        replays[alert.alert_id] = replay
    return replays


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
        # The engine reports unique aggregate buckets after deduplication.
        if validation.row_count != len(df) or len(df) > row_count:
            raise ValueError("Inconsistent aggregate count")
        skip_dates = db.excluded(conn, owner)
        results = engine.run_scan(
            df,
            skip_dates=skip_dates,
            promo_dates=promos,
            releases=releases(df),
        )
        alerts = [Alert.model_validate(a) for a in results]
        replays = build_replays(engine, df, alerts, set(skip_dates).union(promos))
        scan_id = "scn_" + uuid4().hex
        data_end = pd.Timestamp(df["date"].max()).date()
        with db.write(conn):
            reranker.rank(conn, owner, alerts, state.min_labels)
            db.store_feed(conn, owner, scan_id, alerts, replays)
            incidents.verify(conn, owner, df)
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - external engine errors may include CSV values
        raise problem(
            502, "ENGINE_ERROR", "The engine failed or returned incompatible results."
        ) from None
    finally:
        del df, raw
    return ScanResult(
        scan_id=scan_id,
        data_end=data_end,
        validation=validation,
        alerts=alerts,
        zero_raw_data_retained=True,
    )
