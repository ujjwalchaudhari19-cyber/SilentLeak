import hmac
import json
import os
import re
import secrets
from concurrent.futures import Future
from datetime import UTC, datetime, timedelta
from threading import Lock
from typing import Annotated, Literal
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from firebase_admin import auth as firebase_auth
from firebase_admin import exceptions as firebase_errors
from pydantic import EmailStr, Field, SecretStr

from .errors import problem
from .schemas import Contract

passwords = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


class FirebaseVerifier:
    """Share one in-progress verification across simultaneous dashboard reads."""

    def __init__(self):
        self._lock = Lock()
        self._pending: dict[str, Future[str]] = {}

    def uid(self, token: str, app) -> str:
        with self._lock:
            pending = self._pending.get(token)
            if pending is None:
                self._pending[token] = Future()
        if pending is not None:
            return pending.result()
        try:
            check_revoked = os.getenv("SILENTLEAK_CHECK_REVOKED", "true").lower() not in {
                "0",
                "false",
                "no",
            }
            claims = firebase_auth.verify_id_token(
                token, app=app, check_revoked=check_revoked
            )
            uid = claims["uid"]
        except Exception as error:
            with self._lock:
                self._pending.pop(token).set_exception(error)
            raise
        else:
            # Never reuse a completed authorization decision for a later request.
            with self._lock:
                self._pending.pop(token).set_result(uid)
            return uid


class Credentials(Contract):
    email: EmailStr
    password: SecretStr = Field(min_length=1, max_length=1024)


class Token(Contract):
    access_token: str
    token_type: Literal["bearer"] = "bearer"
    mode: Literal["user", "guest"]
    email: EmailStr | None = None


def load_secret(path):
    if not path.exists():
        with path.open("xb") as f:
            f.write(secrets.token_bytes(32))
    key = path.read_bytes()
    if len(key) < 32:
        raise ValueError("Invalid local secret")
    return key


def digest(request, email):
    identity = "account:" + email.strip().casefold()
    return hmac.digest(request.app.state.secret, identity.encode(), "sha256").hex()


def issue(request, subject, email=None):
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "sub": subject,
            "iat": now,
            "exp": now + timedelta(hours=8),
            "jti": uuid4().hex,
        },
        request.app.state.secret,
        algorithm="HS256",
    )
    return Token(access_token=token, mode="user" if email else "guest", email=email)


def identity(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    unauthorized = problem(401, "UNAUTHORIZED", "Sign in or start a guest session.")
    if not credentials:
        raise unauthorized
    token = credentials.credentials
    state = request.app.state
    try:
        algorithm = jwt.get_unverified_header(token).get("alg")
        if algorithm == "HS256":
            claims = jwt.decode(
                token,
                state.secret,
                algorithms=["HS256"],
                options={"require": ["sub", "iat", "exp"]},
            )
            subject = claims["sub"]
            if state.production and not subject.startswith("guest_"):
                raise unauthorized
            return subject
    except jwt.InvalidTokenError:
        raise unauthorized from None
    if algorithm != "RS256" or state.firebase_app is None:
        raise unauthorized
    try:
        uid = state.firebase_verifier.uid(token, state.firebase_app)
    except (
        firebase_auth.InvalidIdTokenError,
        firebase_auth.UserDisabledError,
        firebase_auth.UserNotFoundError,
        ValueError,
    ):
        raise unauthorized from None
    except firebase_errors.FirebaseError:
        raise problem(
            503, "AUTH_UNAVAILABLE", "Sign-in verification is temporarily unavailable."
        ) from None
    identity_key = ("firebase:" + uid).encode()
    return "user_" + hmac.digest(state.secret, identity_key, "sha256")[:16].hex()


Principal = Annotated[str, Depends(identity)]


def memberships(subject):
    """Grants are keyed by registered random account IDs, never by submitted email."""
    if not subject.startswith("user_"):
        return []
    try:
        config = json.loads(os.getenv("SILENTLEAK_TEAMS", "{}"))
        grants = []
        for account, group in config.items():
            if not re.fullmatch(r"user_[0-9a-f]{32}", account):
                raise ValueError
            role = group["members"].get(subject)
            if role in ("viewer", "analyst") and account != subject:
                grants.append({"id": account, "name": group["name"], "role": role})
        return grants
    except (ValueError, TypeError, KeyError, AttributeError):
        raise problem(
            503, "TEAM_CONFIG", "Workspace configuration is invalid."
        ) from None


def current_owner(request: Request, subject: Principal) -> str:
    target = request.headers.get("X-Workspace")
    if not target or target == subject:
        return subject
    grant = next((g for g in memberships(subject) if g["id"] == target), None)
    if grant:
        allowed = {"/api/ask"}
        if grant["role"] == "analyst":
            allowed.update({"/api/feedback", "/api/incidents", "/api/tickets/draft"})
        if request.method == "GET" or request.url.path in allowed:
            return target
    raise problem(
        403, "WORKSPACE_DENIED", "Your role does not allow this workspace action."
    )


Owner = Annotated[str, Depends(current_owner)]
