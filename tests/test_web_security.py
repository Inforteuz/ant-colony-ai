import importlib
import os
import stat
from dataclasses import replace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from ant_colony.web_security import (
    COOKIE, AuthStore, OwnerAccessMiddleware, SecuritySettings, auth_router,
    fingerprint, hash_password, verify_password,
)
from ant_colony.config import STATIC_DIR

PASSWORD = "test-only-owner-password-9381"


@pytest.fixture(scope="module")
def password_hash():
    return hash_password(PASSWORD)


def build_app(settings, store):
    app = FastAPI()
    app.include_router(auth_router(settings, store, STATIC_DIR))

    @app.get("/api/private")
    def private():
        return {"private": True}

    @app.post("/api/private")
    def change():
        return {"changed": True}

    app.add_middleware(OwnerAccessMiddleware, settings=settings, store=store)
    return app


@pytest.fixture
def access(tmp_path, password_hash):
    settings = SecuritySettings(password_hash=password_hash)
    store = AuthStore(tmp_path / "auth.sqlite3")
    return settings, store, TestClient(build_app(settings, store), base_url="http://localhost")


def sign_in(client):
    response = client.post("/api/auth/login", json={"password": PASSWORD})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.json()["csrf_token"]}


def test_password_is_salted_and_verified(password_hash):
    assert verify_password(PASSWORD, password_hash)
    assert not verify_password("wrong", password_hash)
    assert hash_password(PASSWORD) != password_hash
    assert PASSWORD not in password_hash


@pytest.mark.parametrize("value", ["", "short", "a" * 1025])
def test_rejects_unsafe_password_length(value):
    with pytest.raises(ValueError):
        hash_password(value)


@pytest.mark.parametrize("value", ["plaintext", "scrypt$bad$bad", "scrypt$00$00"])
def test_malformed_hash_fails_closed(value):
    with pytest.raises(ValueError):
        SecuritySettings(password_hash=value)
    assert not verify_password(PASSWORD, value)


def test_anonymous_reads_and_mutations_denied(access):
    _, _, client = access
    assert client.get("/api/private").status_code == 401
    assert client.post("/api/private").status_code == 401
    assert client.get("/openapi.json").status_code == 401
    assert client.get("/docs").status_code == 401
    response = client.get("/", follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "/login"


def test_no_password_is_locked_not_an_auth_bypass(tmp_path):
    settings = SecuritySettings(password_hash="")
    client = TestClient(build_app(settings, AuthStore(tmp_path / "locked.sqlite3")))
    assert client.get("/api/private").status_code == 401
    assert client.get("/api/auth/status").json() == {
        "configured": False, "authenticated": False, "csrf_token": None,
    }
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 503
    assert client.get("/health/live").status_code == 200
    assert client.get("/health/ready").status_code == 503


def test_login_cookie_and_protected_access(access):
    _, store, client = access
    response = client.post("/api/auth/login", json={"password": PASSWORD})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=strict" in cookie and "path=/" in cookie
    assert "max-age=43200" in cookie
    assert client.get("/api/private").json() == {"private": True}
    token = client.cookies.get(COOKIE)
    with store.connect() as db:
        row = db.execute("SELECT * FROM auth_sessions").fetchone()
        assert row["token_hash"] == fingerprint(token) and token != row["token_hash"]


def test_invalid_and_forged_cookies_denied(access):
    _, _, client = access
    client.cookies.set(COOKIE, "forged")
    assert client.get("/api/private").status_code == 401


def test_csrf_required_and_same_origin_mutation_succeeds(access):
    _, _, client = access
    headers = sign_in(client)
    assert client.post("/api/private").status_code == 403
    assert client.post("/api/private", headers={"X-CSRF-Token": "wrong"}).status_code == 403
    assert client.post("/api/private", headers=headers).json() == {"changed": True}


@pytest.mark.parametrize("origin", ["https://evil.example", "null", "http://localhost.evil.example"])
def test_login_csrf_rejected(access, origin):
    _, _, client = access
    assert client.post("/api/auth/login", json={"password": PASSWORD},
                       headers={"Origin": origin}).status_code == 403


def test_cross_origin_mutation_rejected_even_with_csrf(access):
    _, _, client = access
    headers = sign_in(client)
    assert client.post("/api/private", headers={**headers, "Origin": "https://evil.example"}).status_code == 403
    assert client.post("/api/private", headers={**headers, "Sec-Fetch-Site": "cross-site"}).status_code == 403
    assert client.post("/api/private", headers={**headers, "Origin": "http://localhost"}).status_code == 200


def test_cors_preflight_never_grants_cross_origin_credentials(access):
    _, _, client = access
    response = client.options("/api/private", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST",
    })
    assert "access-control-allow-origin" not in response.headers


def test_logout_revokes_replayed_session(access):
    settings, store, client = access
    headers = sign_in(client)
    token = client.cookies.get(COOKIE)
    assert client.post("/api/auth/logout").status_code == 403
    assert client.post("/api/auth/logout", headers=headers).status_code == 200
    assert store.session(token, settings) is None
    client.cookies.set(COOKIE, token)
    assert client.get("/api/private").status_code == 401


def test_login_rotates_previous_session(access):
    settings, store, client = access
    sign_in(client)
    old_token = client.cookies.get(COOKIE)
    sign_in(client)
    assert client.cookies.get(COOKIE) != old_token
    assert store.session(old_token, settings) is None


def test_sessions_persist_expire_and_follow_password_rotation(access):
    settings, store, client = access
    sign_in(client)
    token = client.cookies.get(COOKIE)
    assert AuthStore(store.path).session(token, settings)
    assert not store.session(token, replace(settings, password_hash=hash_password(PASSWORD + "new")))
    with store.connect() as db:
        db.execute("UPDATE auth_sessions SET expires_at = 0")
    assert client.get("/api/private").status_code == 401


def test_rate_limit_persists_and_ignores_forwarded_ip(access):
    _, store, client = access
    for index in range(5):
        assert client.post("/api/auth/login", json={"password": "wrong"},
                           headers={"X-Forwarded-For": f"203.0.113.{index}"}).status_code == 401
    response = client.post("/api/auth/login", json={"password": PASSWORD})
    assert response.status_code == 429 and response.headers["retry-after"] == "900"
    assert not AuthStore(store.path).reserve_login_attempt("testclient")
    with store.connect() as db:
        db.execute("UPDATE auth_attempts SET created_at = 0")
    assert client.post("/api/auth/login", json={"password": PASSWORD}).status_code == 200


def test_global_throttle_bounds_distributed_hashing(access):
    _, store, _ = access
    for index in range(50):
        assert store.reserve_login_attempt(f"test-peer-{index}")
    assert not store.reserve_login_attempt("another-peer")


def test_request_payload_bounds(access):
    _, _, client = access
    assert client.post("/api/auth/login", json={"password": "x" * 1025}).status_code == 422
    assert client.post("/api/auth/login", data={"password": PASSWORD}).status_code == 422


def test_admin_audit_never_records_secrets_or_query_strings(access):
    _, store, client = access
    headers = sign_in(client)
    client.post("/api/private?api_key=never-log-this", json={"token": "never-log-this"}, headers=headers)
    response = client.get("/api/security/audit")
    assert response.status_code == 200
    assert "never-log-this" not in response.text and PASSWORD not in response.text
    assert client.cookies.get(COOKIE) not in response.text
    assert any(row["action"] == "login_succeeded" for row in response.json()["events"])
    assert any(row["route"] == "/api/private" and row["status"] == 200
               for row in response.json()["events"])
    assert stat.S_IMODE(store.path.stat().st_mode) == 0o600


def test_legacy_execution_and_deployment_stay_disabled(access):
    _, _, client = access
    headers = sign_in(client)
    for path in ["/api/terminal/exec", "/api/deploy/github", "/api/deploy/netlify"]:
        assert client.post(path, json={"command": "echo should-not-run"}, headers=headers).status_code == 403


@pytest.mark.parametrize("path", ["/login", "/api/auth/status", "/health/live"])
def test_security_headers_also_on_public_responses(access, path):
    _, _, client = access
    response = client.get(path)
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]


@pytest.mark.parametrize("kwargs", [
    {"public_url": "http://agents.example.com", "production": True},
    {"public_url": "https://agents.example.com", "production": True, "password_hash": ""},
    {"public_url": "https://owner:password@agents.example.com"},
    {"public_url": "https://agents.example.com/path"},
    {"session_seconds": 0},
])
def test_invalid_production_config_rejected(password_hash, kwargs):
    with pytest.raises(ValueError):
        SecuritySettings(**{"password_hash": password_hash, **kwargs})


def test_production_uses_secure_cookie_and_canonical_origin(tmp_path, password_hash):
    settings = SecuritySettings(password_hash, "https://agents.example.com", True)
    client = TestClient(build_app(settings, AuthStore(tmp_path / "production.sqlite3")),
                        base_url="https://agents.example.com")
    response = client.post("/api/auth/login", json={"password": PASSWORD},
                           headers={"Origin": "https://agents.example.com"})
    assert response.status_code == 200 and "Secure" in response.headers["set-cookie"]
    assert response.headers["strict-transport-security"] == "max-age=31536000"


@pytest.fixture(scope="module")
def real_server(password_hash):
    # Do not enter TestClient's lifespan: upstream startup launches provider probes
    # and a workspace janitor. Real routes are tested with no external side effects.
    with patch.dict(os.environ, {"ANT_ADMIN_PASSWORD_HASH": password_hash}):
        return importlib.import_module("ant_colony.server")


@pytest.mark.parametrize("path", [
    "/api/roles", "/api/usage/summary", "/api/provider-connections",
    "/api/workspace/file?path=.env", "/api/attachments/unknown/download",
    "/api/orchestrator/stream", "/api/telegram/status", "/docs", "/openapi.json",
    "/static/index.html", "/static/js/app.js", "/static/js/owner-session.js",
])
def test_real_application_has_no_unprotected_admin_surfaces(real_server, path):
    client = TestClient(real_server.app, base_url="http://localhost")
    assert client.get(path).status_code == 401


def test_real_application_login_ui_and_terminal_gate(real_server):
    client = TestClient(real_server.app, base_url="http://localhost")
    assert client.get("/login").status_code == 200
    assert client.get("/static/js/auth-login.js").status_code == 200
    assert client.get("/static/css/auth.css").status_code == 200
    headers = sign_in(client)
    assert client.get("/").status_code == 200
    assert client.get("/api/roles").status_code == 200
    assert client.get("/static/js/owner-session.js").status_code == 200
    assert client.post("/api/terminal/exec", json={"command": "echo should-not-run"},
                       headers=headers).status_code == 403


def test_real_application_rejects_unknown_host(real_server):
    client = TestClient(real_server.app, base_url="http://untrusted.example")
    assert client.get("/login").status_code == 400
