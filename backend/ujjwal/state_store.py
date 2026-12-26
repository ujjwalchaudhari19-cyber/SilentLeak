"""Atomic, restart-safe JSON persistence for team and monitoring metadata.

Keeps SilentLeak's strict 4-table SQLite privacy schema untouched while allowing
non-secret operational metadata (store profiles, incident assignments, audit logs,
monitoring watermarks, and scan execution logs) to survive process restarts.
"""

from __future__ import annotations

import json
import os
import tempfile
from pathlib import Path
from typing import Any


class JsonStateStore:
    """Thread/crash-safer atomic JSON document store (temp file + os.replace)."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self, default: dict[str, Any] | None = None) -> dict[str, Any]:
        if not self.path.is_file():
            return dict(default) if default is not None else {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else (dict(default) if default is not None else {})
        except (OSError, ValueError, TypeError):
            return dict(default) if default is not None else {}

    def save(self, payload: dict[str, Any]) -> None:
        if not isinstance(payload, dict):
            raise TypeError("State payload must be a dict.")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        serialized = json.dumps(payload, indent=2, sort_keys=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self.path.parent), suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                handle.write(serialized)
            os.replace(tmp_name, self.path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
