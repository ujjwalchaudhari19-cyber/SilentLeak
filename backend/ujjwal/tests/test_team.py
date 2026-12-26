"""Unit tests for Phase 5 business and team workflows."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone

import pytest

from backend.ujjwal.team import (
    AssignmentBook,
    AuditLog,
    InviteManager,
    StoreRegistry,
    build_weekly_report,
    has_permission,
)


def test_rbac_permission_matrix():
    assert has_permission("owner", "scan") is True
    assert has_permission("owner", "invite") is True
    assert has_permission("owner", "deliver") is True
    assert has_permission("analyst", "assign") is True
    assert has_permission("analyst", "feedback") is True
    assert has_permission("analyst", "scan") is False
    assert has_permission("analyst", "invite") is False
    assert has_permission("viewer", "view") is True
    assert has_permission("viewer", "report_view") is True
    assert has_permission("viewer", "feedback") is False
    assert has_permission("viewer", "assign") is False


def test_multi_store_registry_and_onboarding():
    registry = StoreRegistry()
    registry.register(
        workspace_id="user_abc",
        role="owner",
        store_id="store_india",
        name="Main India Store",
        schedule="daily",
        data_source_type="postgres_readonly",
        min_daily_loss_inr=10000,
    )
    registry.register(
        workspace_id="user_abc",
        role="owner",
        store_id="store_eu",
        name="EU Checkout",
        schedule="weekly",
    )
    stores = registry.list_for_workspace("user_abc")
    assert len(stores) == 2
    assert registry.list_for_workspace("user_other") == []

    with pytest.raises(PermissionError):
        registry.register("user_abc", "viewer", "store_x", "Blocked")


def test_team_invite_create_accept_and_expiry():
    invites = InviteManager()
    invite, token = invites.create_invite(
        workspace_id="user_abc",
        actor_id="user_abc",
        actor_role="owner",
        invite_role="analyst",
        ttl_hours=24,
    )
    assert invite.role == "analyst"
    assert invite.token_digest != token

    accepted = invites.accept_invite(token, member_id="user_member1")
    assert accepted.accepted_by == "user_member1"

    with pytest.raises(ValueError):
        invites.accept_invite(token, member_id="user_member2")

    _, expired_token = invites.create_invite(
        workspace_id="user_abc",
        actor_id="user_abc",
        actor_role="owner",
        invite_role="viewer",
        ttl_hours=1,
    )
    future = datetime.now(timezone.utc) + timedelta(hours=2)
    with pytest.raises(ValueError):
        invites.accept_invite(expired_token, member_id="user_member3", now=future)

    with pytest.raises(PermissionError):
        invites.create_invite("user_abc", "user_a", "analyst", "viewer")


def test_assignment_book_and_audit_log():
    assignments = AssignmentBook()
    audit = AuditLog()

    rec = assignments.assign(
        workspace_id="user_abc",
        alert_id="alt_upi_iphone_maharashtra",
        start_date="2026-12-09",
        assignee_id="user_eng1",
        actor_id="user_abc",
        actor_role="analyst",
    )
    assert rec.assignee_id == "user_eng1"
    assert assignments.get("user_abc", "alt_upi_iphone_maharashtra", "2026-12-09") == rec

    with pytest.raises(PermissionError):
        assignments.assign("user_abc", "alt_x", "2026-12-09", "user_e", "user_v", "viewer")

    audit.record("user_abc", "user_abc", "incident_assigned", "alt_upi_iphone_maharashtra", "to user_eng1")
    audit.record("user_other", "user_other", "scan", "scn_1")

    entries = audit.list_for_workspace("user_abc", role="owner")
    assert len(entries) == 1
    assert entries[0]["action"] == "incident_assigned"

    with pytest.raises(PermissionError):
        audit.list_for_workspace("user_abc", role="viewer")


def test_weekly_report_generation():
    incidents = [
        {
            "alert": {
                "slice": "UPI × iPhone × Maharashtra",
                "daily_loss_inr": 40000,
                "leak_dates": ["2026-12-09", "2026-12-10", "2026-12-11"],
                "status": "confirmed_leak",
            },
            "progress": {"stage": "confirmed"},
        },
        {
            "alert": {
                "slice": "Card × Desktop × Delhi",
                "daily_loss_inr": 15000,
                "leak_dates": ["2026-12-08", "2026-12-09", "2026-12-10"],
                "status": "confirmed_leak",
            },
            "progress": {"stage": "resolved"},
        },
        {
            "alert": {
                "slice": "NetBanking × Desktop × Goa",
                "daily_loss_inr": 5000,
                "leak_dates": ["2026-12-10", "2026-12-11", "2026-12-12"],
                "status": "false_alarm",
            },
            "progress": {"stage": "false_alarm"},
        },
        {
            "alert": {
                "slice": "Old Slice",
                "daily_loss_inr": 99999,
                "leak_dates": ["2026-11-01", "2026-11-02", "2026-11-03"],
                "status": "confirmed_leak",
            },
            "progress": {"stage": "confirmed"},
        },
    ]
    report = build_weekly_report("user_abc", "Main Store", incidents, "2026-12-07", "2026-12-13")
    assert report["total_incidents"] == 3
    assert report["confirmed_incidents"] == 1
    assert report["resolved_incidents"] == 1
    assert report["false_alarms"] == 1
    assert report["active_daily_loss_inr"] == 40000
    assert report["recovered_daily_inr"] == 15000
    assert report["top_slice"] == "UPI × iPhone × Maharashtra"
    assert "₹40,000/day" in report["summary_text"]
    assert "₹15,000/day" in report["summary_text"]
