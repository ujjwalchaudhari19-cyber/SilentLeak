import json
import pytest

from .. import delivery
from .conftest import upload, vote, DATES


def test_parallel_reads_share_only_the_active_verification(monkeypatch):
    from concurrent.futures import Future, ThreadPoolExecutor
    from threading import Event
    from .. import auth

    verifier = auth.FirebaseVerifier()
    started, waiting, release = Event(), Event(), Event()
    calls = []

    class ObservedFuture(Future):
        def result(self, timeout=None):
            waiting.set()
            return super().result(timeout=5)

    def verify(token, *, app, check_revoked):
        assert check_revoked
        calls.append(token)
        if token == "first":
            started.set()
            assert release.wait(5)
        return {"uid": token}

    monkeypatch.setattr(auth, "Future", ObservedFuture)
    monkeypatch.setattr(auth.firebase_auth, "verify_id_token", verify)
    with ThreadPoolExecutor(max_workers=3) as pool:
        first = pool.submit(verifier.uid, "first", None)
        assert started.wait(5)
        second = pool.submit(verifier.uid, "first", None)
        try:
            assert waiting.wait(5)
            assert pool.submit(verifier.uid, "other", None).result(timeout=5) == "other"
        finally:
            release.set()
        assert first.result() == second.result() == "first"
    assert calls == ["first", "other"]
    assert verifier.uid("first", None) == "first"
    assert calls == ["first", "other", "first"]


def test_verification_outage_retry_and_revocation(api, monkeypatch):
    from firebase_admin import auth

    api.app.state.firebase_app = object()
    api.app.state.production = True
    api.headers["Authorization"] = "Bearer eyJhbGciOiJSUzI1NiJ9.e30.dGVzdA"
    outcomes = iter([
        auth.CertificateFetchError("private diagnostic", OSError("offline")),
        {"uid": "account"},
        auth.RevokedIdTokenError("revoked"),
    ])

    def verify(token, *, app, check_revoked):
        assert check_revoked
        result = next(outcomes)
        if isinstance(result, Exception):
            raise result
        return result

    monkeypatch.setattr(auth, "verify_id_token", verify)
    outage = api.get("/api/alerts")
    assert outage.status_code == 503
    assert outage.json() == {
        "error": {
            "code": "AUTH_UNAVAILABLE",
            "message": "Sign-in verification is temporarily unavailable.",
            "details": {},
        }
    }
    assert api.get("/api/alerts").status_code == 200
    assert api.get("/api/alerts").status_code == 401
    for action in ("register", "login"):
        result = api.post(
            f"/api/auth/{action}", json={"email": "test@example.org", "password": "test"}
        )
        assert result.status_code == 403
        assert result.json()["error"]["code"] == "FIREBASE_REQUIRED"


def test_firebase_workspace_isolation_and_privacy(api, monkeypatch):
    from base64 import urlsafe_b64decode, urlsafe_b64encode
    from firebase_admin import auth

    api.app.state.firebase_app = object()
    api.app.state.production = True

    def verify(token, *, app, check_revoked):
        assert app is api.app.state.firebase_app and check_revoked
        uid = urlsafe_b64decode(token.split(".")[-1] + "==").decode()
        if uid == "revoked":
            raise auth.RevokedIdTokenError("revoked")
        return {"uid": uid}

    monkeypatch.setattr(auth, "verify_id_token", verify)
    for uid in ("one", "two", "revoked"):
        signature = urlsafe_b64encode(uid.encode()).decode().rstrip("=")
        api.headers["Authorization"] = "Bearer eyJhbGciOiJSUzI1NiJ9.e30." + signature
        if uid == "one":
            assert upload(api).is_success
            assert vote(api).is_success
            assert api.get("/api/privacy/status").is_success
            owner = api.get("/api/workspaces").json()[0]["id"]
            assert len(owner) == 37
        elif uid == "two":
            assert api.get("/api/incidents").json() == []
            assert (
                api.get("/api/incidents", headers={"X-Workspace": owner}).status_code
                == 403
            )
        else:
            assert api.get("/api/incidents").status_code == 401


def register(client, name):
    token = client.post(
        "/api/auth/register",
        json=dict(email=name + "@example.com", password="local-test-account"),
    ).json()["access_token"]
    client.headers["Authorization"] = "Bearer " + token
    return client.get("/api/workspaces").json()[0]["id"]


def test_roles_and_isolation(api, monkeypatch):
    owner = register(api, "one")
    assert upload(api).is_success
    other = register(api, "two")
    assert api.get("/api/incidents").json() == []
    api.headers["X-Workspace"] = owner
    assert api.get("/api/incidents").status_code == 403
    for role in ("viewer", "analyst"):
        monkeypatch.setenv(
            "SILENTLEAK_TEAMS",
            json.dumps({owner: dict(name="Store", members={other: role})}),
        )
        assert api.get("/api/workspaces").json()[1]["role"] == role
        assert api.get("/api/incidents").json()[0]["alert"]["alert_id"] == "upi"
        assert upload(api).status_code == 403
        assert vote(api).status_code == (403 if role == "viewer" else 200)
        assert (
            api.post("/api/delivery/preview", json={"alert_id": "upi"}).status_code
            == 403
        )
    monkeypatch.delenv("SILENTLEAK_TEAMS")
    assert api.get("/api/alerts").status_code == 403


def test_questions(guest):
    upload(guest)
    for topic in (
        "why",
        "release",
        "impact",
        "history",
        "recovery",
        "baseline",
        "priority",
        "engineering",
    ):
        q = dict(alert_id="upi", start=DATES[0], topic=topic)
        r = guest.post("/api/ask", json=q)
        assert r.is_success and r.json()["answer"]
    assert (
        guest.post("/api/ask", json={**q, "raw": "some private text"}).status_code
        == 422
    )
    assert guest.post("/api/ask", json={**q, "alert_id": "absent"}).status_code == 404


def test_delivery_requires_review(api, monkeypatch):
    owner = register(api, "store")
    upload(api)
    payload = {"alert_id": "upi"}
    monkeypatch.delenv("SL_DELIVERY_OWNER", raising=False)
    assert api.post("/api/delivery/preview", json=payload).json()["targets"] == {}
    monkeypatch.setenv("SL_DELIVERY_OWNER", owner)
    monkeypatch.setenv("SL_GITHUB_TOKEN", "test-only")
    monkeypatch.setenv("SL_GITHUB_REPO", "example/issues")
    draft = api.post("/api/delivery/preview", json=payload).json()
    sent = []
    monkeypatch.setattr(delivery, "deliver", lambda *args: sent.append(args))
    body = {**payload, "channel": "github", "revision": draft["revision"]}
    assert api.post("/api/delivery/send", json=body).status_code == 422
    body["approved"] = True
    assert (
        api.post("/api/delivery/send", json={**body, "revision": "stale"}).status_code
        == 409
    )
    assert not sent
    assert api.post("/api/delivery/send", json=body).is_success
    assert sent == [("github", "example/issues", draft["title"], draft["body"])]
    vote(api)
    assert api.post("/api/delivery/send", json=body).status_code == 409


@pytest.mark.parametrize("channel", ["slack", "jira", "github", "email"])
def test_provider_adapters_are_mocked(monkeypatch, channel):
    from unittest.mock import MagicMock

    for name in (
        "SLACK_WEBHOOK",
        "JIRA_EMAIL",
        "JIRA_TOKEN",
        "GITHUB_TOKEN",
        "SMTP_HOST",
        "SMTP_PASSWORD",
        "SMTP_USER",
    ):
        monkeypatch.setenv("SL_" + name, "test@example.com")
    http, smtp = MagicMock(), MagicMock()
    monkeypatch.setattr(delivery.httpx, "Client", http)
    monkeypatch.setattr(delivery.smtplib, "SMTP_SSL", smtp)
    delivery.deliver(
        channel,
        "test@example.com" if channel == "email" else "example/BUG",
        "Incident",
        "Review it",
    )
    if channel == "email":
        smtp.return_value.__enter__.return_value.send_message.assert_called_once()
    else:
        http.return_value.__enter__.return_value.post.assert_called_once()


def test_database_scan_allowlist_and_secret_redaction(monkeypatch):
    from datetime import date, timedelta
    from ..routes import scan
    from ..routes.scan import DatabaseScan

    yesterday = date.today() - timedelta(days=1)
    data = DatabaseScan(
        host="db.example",
        database="store",
        username="readonly",
        password="private-password",
        start_date=yesterday - timedelta(days=30),
        end_date=yesterday,
    )
    monkeypatch.delenv("SILENTLEAK_DATABASE_HOSTS", raising=False)
    from ..errors import problem

    with pytest.raises(Exception) as blocked:
        scan.read_database(data)
    assert getattr(blocked.value, "status_code", None) == 403
    monkeypatch.setenv("SILENTLEAK_DATABASE_HOSTS", "db.example")

    def fake_query(dsn, start, end):
        assert "private-password" in dsn
        return b"date,payment_method,device,state,app_version,attempts,successes,attempted_amount_inr\n"

    monkeypatch.setattr(scan, "fetch_database_csv", fake_query, raising=False)
    with pytest.raises(Exception) as invalid:
        scan.read_database(data)
    assert "private-password" not in str(invalid.value)


def test_initialize_firebase_supports_json_env_and_missing(tmp_path, monkeypatch):
    from types import SimpleNamespace
    from .. import main as app_main

    monkeypatch.setenv("FIREBASE_PROJECT_ID", "silentleak")
    monkeypatch.delenv("SILENTLEAK_FIREBASE_CREDENTIALS", raising=False)
    monkeypatch.delenv("SILENTLEAK_FIREBASE_CREDENTIALS_JSON", raising=False)
    monkeypatch.delenv("FIREBASE_SERVICE_ACCOUNT_JSON", raising=False)

    # Local non-production without file returns None cleanly
    assert app_main.initialize_firebase(tmp_path, production=False) is None

    # Invalid JSON raises clear error
    monkeypatch.setenv("SILENTLEAK_FIREBASE_CREDENTIALS_JSON", "{not-json")
    with pytest.raises(RuntimeError, match="invalid"):
        app_main.initialize_firebase(tmp_path, production=True)

    # Valid JSON initializes Firebase app with Certificate(dict)
    captured = {}

    def fake_cert(arg):
        captured["cert"] = arg
        return SimpleNamespace(project_id="silentleak")

    monkeypatch.setattr(app_main.credentials, "Certificate", fake_cert)
    monkeypatch.setattr(
        app_main.firebase_admin,
        "initialize_app",
        lambda cred, opts, name: {"cred": cred, "opts": opts, "name": name},
    )
    monkeypatch.setenv(
        "SILENTLEAK_FIREBASE_CREDENTIALS_JSON",
        json.dumps({"type": "service_account", "project_id": "silentleak"}),
    )
    res = app_main.initialize_firebase(tmp_path, production=True)
    assert captured["cert"]["project_id"] == "silentleak"
    assert res["opts"]["projectId"] == "silentleak"
