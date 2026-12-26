import sqlite3
from uuid import uuid4

from argon2.exceptions import VerificationError
from fastapi import APIRouter, Request

from ..auth import Credentials, Token, digest, issue, passwords
from ..db import Database
from ..errors import problem

router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post("/register", status_code=201)
def register(data: Credentials, request: Request, conn: Database) -> Token:
    if request.app.state.production:
        raise problem(
            403, "FIREBASE_REQUIRED", "Register through Firebase Authentication."
        )
    uid = "user_" + uuid4().hex
    hashed = passwords.hash(data.password.get_secret_value())
    try:
        with conn:
            conn.execute(
                "INSERT INTO users VALUES(?,?,?)",
                (uid, digest(request, data.email), hashed),
            )
    except sqlite3.IntegrityError:
        raise problem(409, "ACCOUNT_EXISTS", "Account already registered.") from None
    return issue(request, uid, data.email)


@router.post("/login")
def login(data: Credentials, request: Request, conn: Database) -> Token:
    if request.app.state.production:
        raise problem(
            403, "FIREBASE_REQUIRED", "Sign in through Firebase Authentication."
        )
    user = conn.execute(
        "SELECT id,password_hash FROM users WHERE login_digest=?",
        (digest(request, data.email),),
    ).fetchone()
    if user:
        try:
            passwords.verify(user["password_hash"], data.password.get_secret_value())
            return issue(request, user["id"], data.email)
        except VerificationError:
            pass
    raise problem(401, "INVALID_CREDENTIALS", "Invalid email or password.")


@router.post("/guest", response_model_exclude_none=True)
def guest(request: Request) -> Token:
    return issue(request, "guest_" + uuid4().hex)
