"""Manual, reviewed delivery. Clients never choose endpoints or supply message bodies."""

import hashlib
import hmac
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from typing import Literal

import httpx
from fastapi import APIRouter, Request

from . import db
from .auth import Owner, Principal
from .errors import problem
from .schemas import Alert, AlertRef

router = APIRouter(tags=["delivery"])


class Approval(AlertRef):
    channel: Literal["github", "jira", "email", "slack"]
    revision: str
    approved: Literal[True]


def targets(owner):
    env = os.environ
    if not owner.startswith("user_") or env.get("SL_DELIVERY_OWNER") != owner:
        return {}
    result = {}
    repo = env.get("SL_GITHUB_REPO", "")
    if env.get("SL_GITHUB_TOKEN") and re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        result["github"] = repo
    site, project = env.get("SL_JIRA_SITE", ""), env.get("SL_JIRA_PROJECT", "")
    if (
        re.fullmatch(r"[a-z0-9-]+\.atlassian\.net", site)
        and re.fullmatch(r"[A-Z][A-Z0-9]+", project)
        and env.get("SL_JIRA_EMAIL")
        and env.get("SL_JIRA_TOKEN")
    ):
        result["jira"] = site + "/" + project
    if env.get("SL_SLACK_CHANNEL") and re.fullmatch(
        r"https://hooks\.slack\.com/services/[\w/-]+", env.get("SL_SLACK_WEBHOOK", "")
    ):
        result["slack"] = env["SL_SLACK_CHANNEL"]
    if all(
        env.get("SL_" + k)
        for k in ("SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "EMAIL_TO")
    ):
        result["email"] = env["SL_EMAIL_TO"]
    return result


def snapshot(data, request, owner, conn):
    choices = targets(owner)
    row = db.find(conn, owner, data.alert_id)
    a = Alert.model_validate_json(row["summary"])
    title = f"[{a.severity}] Payment success drop · {a.slice}"
    body = (
        f"{a.leak_dates[0]} to {a.leak_dates[-1]}\n"
        f"Success: {a.success_rate_before:g}% to {a.success_rate_after:g}%\n"
        f"Estimated daily loss: ₹{a.daily_loss_inr:,.0f}\n"
        f"Release to check: {a.release_hint or 'no match'}\n"
        "Compare gateway responses and checkout errors for this segment."
    )
    binding = repr(
        (
            "delivery",
            owner,
            row["summary"],
            choices,
            title,
            body,
            os.getenv("SL_SLACK_WEBHOOK", ""),
        )
    )
    revision = hmac.new(
        request.app.state.secret, binding.encode(), hashlib.sha256
    ).hexdigest()
    return dict(targets=choices, title=title, body=body, revision=revision)


@router.post("/delivery/preview")
def preview(data: AlertRef, request: Request, owner: Owner, conn: db.Database):
    return snapshot(data, request, owner, conn)


def deliver(channel, target, title, body):
    env = os.environ
    if channel == "email":
        msg = EmailMessage()
        msg["Subject"], msg["To"], msg["From"] = title, target, env["SL_SMTP_USER"]
        msg.set_content(body)
        with smtplib.SMTP_SSL(
            env["SL_SMTP_HOST"], 465, timeout=8, context=ssl.create_default_context()
        ) as smtp:
            smtp.login(env["SL_SMTP_USER"], env["SL_SMTP_PASSWORD"])
            smtp.send_message(msg)
        return
    with httpx.Client(timeout=8, trust_env=False, follow_redirects=False) as client:
        if channel == "github":
            response = client.post(
                f"https://api.github.com/repos/{target}/issues",
                headers={"Authorization": "Bearer " + env["SL_GITHUB_TOKEN"]},
                json={"title": title, "body": body},
            )
        elif channel == "slack":
            response = client.post(
                env["SL_SLACK_WEBHOOK"],
                json={
                    "blocks": [
                        {
                            "type": "section",
                            "text": {"type": "plain_text", "text": title + "\n" + body},
                        }
                    ]
                },
            )
        else:
            site, project = target.split("/")
            response = client.post(
                f"https://{site}/rest/api/3/issue",
                auth=(env["SL_JIRA_EMAIL"], env["SL_JIRA_TOKEN"]),
                json={
                    "fields": {
                        "project": {"key": project},
                        "issuetype": {"name": "Bug"},
                        "summary": title,
                        "description": {
                            "type": "doc",
                            "version": 1,
                            "content": [
                                {
                                    "type": "paragraph",
                                    "content": [{"type": "text", "text": line}],
                                }
                                for line in body.splitlines()
                            ],
                        },
                    }
                },
            )
        response.raise_for_status()


@router.post("/delivery/send")
def send(
    data: Approval,
    request: Request,
    owner: Owner,
    subject: Principal,
    conn: db.Database,
):
    if owner != subject:
        raise problem(403, "WORKSPACE_DENIED", "Only the owner can send.")
    draft = snapshot(data, request, owner, conn)
    target = draft["targets"].get(data.channel)
    if not target or data.revision != draft["revision"]:
        raise problem(
            409, "REVIEW_REQUIRED", "Destination or incident changed. Review again."
        )
    try:
        deliver(data.channel, target, draft["title"], draft["body"])
    except (httpx.HTTPError, OSError, ValueError, KeyError):
        raise problem(
            502,
            "DELIVERY_ERROR",
            "Delivery could not be verified. Check the destination before retrying.",
        ) from None
    return {"sent": True, "channel": data.channel}
