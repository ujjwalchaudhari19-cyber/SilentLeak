import hmac
import secrets
from datetime import UTC, datetime, timedelta
from typing import Annotated, Literal
from uuid import uuid4

import jwt
from argon2 import PasswordHasher
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import EmailStr, Field, SecretStr

from .errors import problem
from .schemas import Contract

passwords = PasswordHasher()
bearer = HTTPBearer(auto_error=False)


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


def current_owner(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> str:
    if credentials:
        try:
            claims = jwt.decode(
                credentials.credentials,
                request.app.state.secret,
                algorithms=["HS256"],
                options={"require": ["sub", "iat", "exp"]},
            )
            return claims["sub"]
        except jwt.InvalidTokenError:
            pass
    raise problem(401, "UNAUTHORIZED", "Sign in or start a guest session.")


Owner = Annotated[str, Depends(current_owner)]
