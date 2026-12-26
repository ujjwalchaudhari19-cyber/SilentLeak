"""Business and team workflows for SilentLeak (Phase 5).

Builds cleanly on existing `auth.py` RBAC roles (`owner`, `analyst`, `viewer`)
without storing raw transaction rows, PII, or database credentials:
- Role-based permission matrix
- Multi-store workspace onboarding registry
- Expiring, token-hashed team invitations
- Incident assignment book
- Bounded, privacy-safe audit log
- Weekly leak & recovery report generator
"""

from __future__ import annotations

import hashlib
import secrets
from collections import deque
from dataclasses import asdict, dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Literal

Role = Literal["owner", "analyst", "viewer"]

PERMISSIONS: dict[Role, frozenset[str]] = {
    "owner": frozenset(
        {
            "view",
            "ask",
            "report_view",
            "feedback",
            "incident_update",
            "assign",
            "ticket_draft",
            "scan",
            "deliver",
            "invite",
            "store_manage",
            "audit_view",
        }
    ),
    "analyst": frozenset(
        {
            "view",
            "ask",
            "report_view",
            "feedback",
            "incident_update",
            "assign",
            "ticket_draft",
        }
    ),
    "viewer": frozenset({"view", "ask", "report_view"}),
}


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def has_permission(role: str, action: str) -> bool:
    """Check whether `role` is permitted to perform `action`."""
    allowed = PERMISSIONS.get(role)  # type: ignore[arg-type]
    return bool(allowed and action in allowed)


def require_permission(role: str, action: str) -> None:
    if not has_permission(role, action):
        raise PermissionError(f"Role '{role}' cannot perform '{action}'.")


@dataclass(frozen=True)
class StoreProfile:
    """Non-secret configuration for one monitored business/store."""

    store_id: str
    workspace_id: str
    name: str
    currency: str = "INR"
    timezone: str = "Asia/Kolkata"
    schedule: Literal["hourly", "daily", "weekly"] = "daily"
    data_source_type: Literal["csv", "postgres_readonly"] = "csv"
    min_daily_loss_inr: float = 0.0
    created_at: str = field(default_factory=lambda: _utc_now().isoformat())

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StoreRegistry:
    """Manage multiple independent stores per workspace without storing credentials."""

    def __init__(self) -> None:
        self._stores: dict[tuple[str, str], StoreProfile] = {}

    def register(
        self,
        workspace_id: str,
        role: Role,
        store_id: str,
        name: str,
        schedule: Literal["hourly", "daily", "weekly"] = "daily",
        data_source_type: Literal["csv", "postgres_readonly"] = "csv",
        min_daily_loss_inr: float = 0.0,
    ) -> StoreProfile:
        require_permission(role, "store_manage")
        profile = StoreProfile(
            store_id=store_id,
            workspace_id=workspace_id,
            name=name.strip(),
            schedule=schedule,
            data_source_type=data_source_type,
            min_daily_loss_inr=max(0.0, float(min_daily_loss_inr)),
        )
        self._stores[(workspace_id, store_id)] = profile
        return profile

    def list_for_workspace(self, workspace_id: str) -> list[dict[str, Any]]:
        return [
            p.to_dict()
            for (ws, _), p in sorted(self._stores.items())
            if ws == workspace_id
        ]

    def get(self, workspace_id: str, store_id: str) -> StoreProfile | None:
        return self._stores.get((workspace_id, store_id))


@dataclass
class TeamInvite:
    """Expiring workspace invitation storing only the SHA-256 digest of its token."""

    invite_id: str
    workspace_id: str
    role: Literal["analyst", "viewer"]
    token_digest: str
    invited_by: str
    expires_at: str
    accepted_by: str | None = None
    accepted_at: str | None = None


class InviteManager:
    """Issue and redeem one-time team invitations."""

    def __init__(self) -> None:
        self._invites: dict[str, TeamInvite] = {}

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode("utf-8")).hexdigest()

    def create_invite(
        self,
        workspace_id: str,
        actor_id: str,
        actor_role: Role,
        invite_role: Literal["analyst", "viewer"],
        ttl_hours: int = 72,
    ) -> tuple[TeamInvite, str]:
        require_permission(actor_role, "invite")
        if invite_role not in ("analyst", "viewer"):
            raise ValueError("Invitations can only grant 'analyst' or 'viewer'.")
        raw_token = secrets.token_urlsafe(24)
        invite_id = "inv_" + secrets.token_hex(6)
        expires = (_utc_now() + timedelta(hours=max(1, ttl_hours))).isoformat()
        record = TeamInvite(
            invite_id=invite_id,
            workspace_id=workspace_id,
            role=invite_role,
            token_digest=self._digest(raw_token),
            invited_by=actor_id,
            expires_at=expires,
        )
        self._invites[record.token_digest] = record
        return record, raw_token

    def accept_invite(
        self,
        raw_token: str,
        member_id: str,
        now: datetime | None = None,
    ) -> TeamInvite:
        digest = self._digest(raw_token)
        record = self._invites.get(digest)
        if record is None:
            raise ValueError("Invalid invitation token.")
        if record.accepted_by is not None:
            raise ValueError("Invitation has already been accepted.")
        current = now or _utc_now()
        if current > datetime.fromisoformat(record.expires_at):
            raise ValueError("Invitation has expired.")
        record.accepted_by = member_id
        record.accepted_at = current.isoformat()
        return record


@dataclass(frozen=True)
class IncidentAssignment:
    workspace_id: str
    alert_id: str
    start_date: str
    assignee_id: str
    assigned_by: str
    assigned_at: str

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AssignmentBook:
    """Track incident ownership inside each workspace."""

    def __init__(self) -> None:
        self._items: dict[tuple[str, str, str], IncidentAssignment] = {}

    def assign(
        self,
        workspace_id: str,
        alert_id: str,
        start_date: str,
        assignee_id: str,
        actor_id: str,
        actor_role: Role,
    ) -> IncidentAssignment:
        require_permission(actor_role, "assign")
        rec = IncidentAssignment(
            workspace_id=workspace_id,
            alert_id=alert_id,
            start_date=start_date,
            assignee_id=assignee_id,
            assigned_by=actor_id,
            assigned_at=_utc_now().isoformat(),
        )
        self._items[(workspace_id, alert_id, start_date)] = rec
        return rec

    def get(
        self, workspace_id: str, alert_id: str, start_date: str
    ) -> IncidentAssignment | None:
        return self._items.get((workspace_id, alert_id, start_date))

    def list_for_workspace(self, workspace_id: str) -> list[dict[str, Any]]:
        return [
            rec.to_dict()
            for (ws, _, _), rec in self._items.items()
            if ws == workspace_id
        ]


@dataclass(frozen=True)
class AuditEntry:
    workspace_id: str
    actor_id: str
    action: str
    target: str
    timestamp: str
    detail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class AuditLog:
    """Bounded, workspace-scoped audit trail containing metadata only."""

    def __init__(self, maxlen: int = 500) -> None:
        self._entries: deque[AuditEntry] = deque(maxlen=max(1, maxlen))

    def record(
        self,
        workspace_id: str,
        actor_id: str,
        action: str,
        target: str,
        detail: str = "",
    ) -> AuditEntry:
        entry = AuditEntry(
            workspace_id=workspace_id,
            actor_id=actor_id,
            action=action,
            target=target,
            timestamp=_utc_now().isoformat(),
            detail=detail[:200],
        )
        self._entries.append(entry)
        return entry

    def list_for_workspace(
        self, workspace_id: str, role: Role, limit: int = 50
    ) -> list[dict[str, Any]]:
        require_permission(role, "audit_view")
        matches = [e.to_dict() for e in self._entries if e.workspace_id == workspace_id]
        return list(reversed(matches[-max(1, limit) :]))


def build_weekly_report(
    workspace_id: str,
    store_name: str,
    incidents: list[dict[str, Any]],
    period_start: str,
    period_end: str,
) -> dict[str, Any]:
    """Summarize leaks, confirmations, false alarms, and recovery for a period."""
    in_period = []
    for inc in incidents:
        alert = inc.get("alert") or {}
        leak_dates = list(alert.get("leak_dates") or [])
        start = leak_dates[0] if leak_dates else ""
        if start and period_start <= start <= period_end:
            in_period.append(inc)

    confirmed = 0
    false_alarms = 0
    resolved = 0
    at_risk_daily = 0.0
    recovered_daily = 0.0
    top_slice: str | None = None
    top_loss = -1.0

    for inc in in_period:
        alert = inc.get("alert") or {}
        progress = inc.get("progress") or {}
        stage = str(progress.get("stage", "detected"))
        loss = float(alert.get("daily_loss_inr", 0.0))

        if stage == "false_alarm" or alert.get("status") == "false_alarm":
            false_alarms += 1
            continue
        if stage == "resolved":
            resolved += 1
            recovered_daily += loss
        else:
            at_risk_daily += loss
            if stage in ("confirmed", "monitoring"):
                confirmed += 1

        if loss > top_loss:
            top_loss = loss
            top_slice = str(alert.get("slice", "")) or None

    summary_text = (
        f"SilentLeak Weekly Report · {store_name} ({period_start} to {period_end})\n"
        f"Total incidents: {len(in_period)} (confirmed={confirmed}, resolved={resolved}, false_alarms={false_alarms})\n"
        f"Active revenue at risk: ₹{at_risk_daily:,.0f}/day\n"
        f"Estimated revenue protected: ₹{recovered_daily:,.0f}/day\n"
        f"Top impacted segment: {top_slice or 'none'}"
    )

    return {
        "workspace_id": workspace_id,
        "store_name": store_name,
        "period_start": period_start,
        "period_end": period_end,
        "total_incidents": len(in_period),
        "confirmed_incidents": confirmed,
        "resolved_incidents": resolved,
        "false_alarms": false_alarms,
        "active_daily_loss_inr": int(round(at_risk_daily)),
        "recovered_daily_inr": int(round(recovered_daily)),
        "top_slice": top_slice,
        "summary_text": summary_text,
    }
