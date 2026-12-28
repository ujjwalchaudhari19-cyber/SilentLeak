"""Checks at the upload boundary before data reaches the shared engine."""

import csv
import math
import re
from datetime import date
from io import StringIO

from .errors import problem
from .schemas import safe_label

COLUMNS = {
    "date",
    "payment_method",
    "device",
    "state",
    "app_version",
    "attempts",
    "successes",
    "attempted_amount_inr",
}
SENSITIVE = re.compile(
    r"(?:email|e_mail|phone|mobile|address|name|customer|user|order|transaction|payment_id|upi_id|card_number|account_id)"
)


def check_bucket(row, line=None):
    day = row["date"]
    if date.fromisoformat(day).isoformat() != day:
        raise ValueError
    for key in ("payment_method", "device", "state", "app_version"):
        safe_label(row[key])
    if len(row["state"].strip()) <= 2:
        raise ValueError
    attempts, successes = row["attempts"], row["successes"]
    if not attempts.isdecimal() or not successes.isdecimal():
        raise ValueError
    if int(successes) > int(attempts):
        raise problem(
            422, "VALIDATION_ERROR", "Successful payments cannot exceed payment attempts.", line=line
        )
    amount = float(row["attempted_amount_inr"])
    if not math.isfinite(amount) or amount < 0:
        raise ValueError


def validate_csv(raw: bytes) -> int:
    """Fail closed on shifted fields, including implicit index columns in CSV readers."""
    line = 1
    try:
        rows = csv.reader(StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
        header = next(rows)
        if len(header) != len(COLUMNS) or set(header) != COLUMNS:
            raise problem(
                422,
                "VALIDATION_ERROR",
                "Upload only the eight aggregate columns.",
                pii_detected=any(
                    SENSITIVE.search(c.strip().casefold())
                    for c in header
                    if c not in COLUMNS
                ),
            )
        count = 0
        for values in rows:
            line = rows.line_num
            if not values:
                continue
            check_bucket(dict(zip(header, values, strict=True)), line)
            count += 1
        if not count:
            raise ValueError
        return count
    except (ValueError, StopIteration, csv.Error):
        raise problem(
            422,
            "VALIDATION_ERROR",
            "Expected valid UTF-8 payment aggregates with full state names and YYYY-MM-DD dates.",
            line=line,
        ) from None
