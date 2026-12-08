"""Keycloak authorization-code + PKCE login. HTTP to the token endpoint is mocked."""

import base64
import hashlib
import json
import logging
from http.cookies import SimpleCookie
from urllib.parse import parse_qs, urlparse
from unittest.mock import patch

import pytest
from fastapi.testclient import TestClient

from project.web import app
from register_id import oidc
from register_id.oidc import DESK_SESSION_COOKIE_NAME, SESSION_COOKIE_NAME

client = TestClient(app)

ACCESS_TOKEN = "keycloak-access-token-do-not-leak"
AUTH_CODE = "keycloak-auth-code-do-not-leak"
CLIENT_SECRET = "keycloak-client-secret-do-not-leak"


@pytest.fixture(autouse=True)
def _isolated_oidc(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_URL", "http://keycloak.test/auth")
    monkeypatch.setenv("KEYCLOAK_PUBLIC_URL", "http://keycloak.test/auth")
    monkeypatch.setenv("KEYCLOAK_INTERNAL_URL", "http://keycloak.test/auth")
    monkeypatch.setenv("KEYCLOAK_REALM", "mosip")
    monkeypatch.setenv("KEYCLOAK_OIDC_CLIENT_ID", "register-id-public")
    monkeypatch.setenv("KEYCLOAK_OIDC_REDIRECT_URI", "http://localhost:8000/api/login/callback")
    monkeypatch.delenv("KEYCLOAK_OIDC_CLIENT_SECRET", raising=False)
    monkeypatch.setenv("REDIS_URL", "")
    monkeypatch.setenv("ENVIRONMENT", "dev")
    monkeypatch.delenv("REGISTER_ID_COOKIE_SECURE", raising=False)
    oidc.reset_store()
    client.cookies.clear()


def _jwt(payload: dict) -> str:
    def enc(value: dict) -> str:
        raw = json.dumps(value, separators=(",", ":")).encode("utf-8")
        return base64.urlsafe_b64encode(raw).decode("ascii").rstrip("=")

    return f"{enc({'alg': 'none', 'typ': 'JWT'})}.{enc(payload)}.sig"


class _TokenResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload
        self.text = ""

    def json(self):
        return self._payload


def _start_query() -> dict[str, str]:
    response = client.get("/api/login/start", follow_redirects=False)
    assert response.status_code == 302
    parsed = urlparse(response.headers["location"])
    assert parsed.scheme == "http"
    assert parsed.netloc == "keycloak.test"
    assert parsed.path == "/auth/realms/mosip/protocol/openid-connect/auth"
    query = parse_qs(parsed.query)
    return {key: values[0] for key, values in query.items()}


def _s256(verifier: str) -> str:
    digest = hashlib.sha256(verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).decode("ascii").rstrip("=")


def _assert_no_secrets(response, *secrets: str) -> None:
    blob = response.text + response.headers.get("set-cookie", "") + response.headers.get("location", "")
    assert "jwtToken" not in blob
    for secret in secrets:
        assert secret not in blob


def _callback(query: dict[str, str], payload: dict, *, secret: str | None = None):
    captured: dict = {}

    def fake_post(url, data=None, timeout=None, allow_redirects=None):
        captured["url"] = url
        captured["data"] = dict(data or {})
        captured["timeout"] = timeout
        captured["allow_redirects"] = allow_redirects
        return _TokenResponse(200, payload)

    with patch("register_id.oidc.requests.post", side_effect=fake_post) as post:
        response = client.get(
            "/api/login/callback",
            params={"code": AUTH_CODE, "state": query["state"]},
        )
    assert post.call_count == 1
    assert captured["url"] == "http://keycloak.test/auth/realms/mosip/protocol/openid-connect/token"
    assert captured["data"]["grant_type"] == "authorization_code"
    assert captured["data"]["code"] == AUTH_CODE
    assert captured["data"]["redirect_uri"] == "http://localhost:8000/api/login/callback"
    assert captured["data"]["client_id"] == "register-id-public"
    assert _s256(captured["data"]["code_verifier"]) == query["code_challenge"]
    if secret is None:
        assert "client_secret" not in captured["data"]
    else:
        assert captured["data"]["client_secret"] == secret
    captured["response"] = response
    return captured


def test_login_routes_are_registered():
    paths = {getattr(route, "path", None) for route in app.routes}
    assert "/api/login/start" in paths
    assert "/api/login/callback" in paths
    assert "/api/login/session" in paths
    assert "/api/login/logout" in paths
    assert "/api/login/face/target" in paths
    assert "/api/login/code/redeem" in paths
    assert "/api/login/face" in paths
    assert "/api/desk/login/start" in paths
    assert "/api/desk/login/callback" in paths
    assert "/api/desk/logout" in paths


def test_start_redirects_with_pkce_and_does_not_call_keycloak():
    with patch("register_id.oidc.requests.post") as post:
        first = _start_query()
        second = _start_query()
    post.assert_not_called()
    assert first["response_type"] == "code"
    assert first["client_id"] == "register-id-public"
    assert first["redirect_uri"] == "http://localhost:8000/api/login/callback"
    assert first["scope"] == "openid"
    assert first["code_challenge_method"] == "S256"
    assert first["state"]
    assert first["code_challenge"]
    assert "code_verifier" not in first
    assert first["state"] != second["state"]
    assert first["code_challenge"] != second["code_challenge"]
    assert 43 <= len(first["code_challenge"]) <= 128


def test_start_requires_client_id(monkeypatch):
    monkeypatch.delenv("KEYCLOAK_OIDC_CLIENT_ID", raising=False)
    with pytest.raises(oidc.OidcConfigError, match="KEYCLOAK_OIDC_CLIENT_ID"):
        oidc.begin_authorization()
    response = client.get("/api/login/start", follow_redirects=False)
    assert response.status_code == 400
    assert "KEYCLOAK_OIDC_CLIENT_ID" in response.json()["detail"]


def test_start_requires_redirect_uri(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_OIDC_REDIRECT_URI", "  ")
    with pytest.raises(oidc.OidcConfigError, match="KEYCLOAK_OIDC_REDIRECT_URI"):
        oidc.begin_authorization()
    response = client.get("/api/login/start", follow_redirects=False)
    assert response.status_code == 400
    assert "KEYCLOAK_OIDC_REDIRECT_URI" in response.json()["detail"]


def test_callback_sets_httponly_session_and_hides_the_access_token():
    query = _start_query()
    id_token = _jwt({"sub": "citizen-sub", "uin": "111122223333"})
    captured = _callback(
        query,
        {
            "access_token": ACCESS_TOKEN,
            "id_token": id_token,
            "token_type": "Bearer",
            "expires_in": 120,
        },
    )
    response = captured["response"]
    assert response.status_code == 200
    assert response.json() == {"authenticated": True, "subject": "citizen-sub", "uin": "111122223333"}
    _assert_no_secrets(response, ACCESS_TOKEN, AUTH_CODE, id_token, captured["data"]["code_verifier"])

    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    morsel = cookie[SESSION_COOKIE_NAME]
    assert morsel.value
    assert morsel.value != ACCESS_TOKEN
    assert morsel["httponly"] is True
    assert morsel["secure"] == ""
    assert morsel["path"] == "/"
    assert morsel["samesite"] == "lax"

    stored = json.loads(oidc._STORE.get(f"session:{morsel.value}"))
    assert stored == {"subject": "citizen-sub", "uin": "111122223333"}
    assert ACCESS_TOKEN not in json.dumps(stored)
    assert "access_token" not in stored

    session = client.get("/api/login/session")
    assert session.status_code == 200
    assert session.json() == {"subject": "citizen-sub", "uin": "111122223333"}
    _assert_no_secrets(session, ACCESS_TOKEN, id_token)

    with patch("register_id.oidc.requests.post") as post:
        replay = client.get(
            "/api/login/callback",
            params={"code": AUTH_CODE, "state": query["state"]},
        )
    post.assert_not_called()
    assert replay.status_code == 400
    assert AUTH_CODE not in replay.text


def test_browser_callback_redirects_to_the_signed_in_page():
    query = _start_query()
    id_token = _jwt({"sub": "citizen-sub", "uin": "111122223333"})

    def fake_post(url, data=None, timeout=None, allow_redirects=None):
        return _TokenResponse(
            200,
            {"access_token": ACCESS_TOKEN, "id_token": id_token, "token_type": "Bearer", "expires_in": 120},
        )

    with patch("register_id.oidc.requests.post", side_effect=fake_post):
        response = client.get(
            "/api/login/callback",
            params={"code": AUTH_CODE, "state": query["state"]},
            headers={"Accept": "text/html"},
            follow_redirects=False,
        )
    assert response.status_code == 302
    assert response.headers["location"] == "/login"
    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    assert cookie[SESSION_COOKIE_NAME].value
    session = client.get("/api/login/session")
    assert session.json()["uin"] == "111122223333"


def test_session_omits_uin_when_the_claim_is_absent():
    query = _start_query()
    captured = _callback(
        query,
        {"access_token": ACCESS_TOKEN, "id_token": _jwt({"sub": "citizen-sub"}), "expires_in": 90},
    )
    assert captured["response"].status_code == 200
    cookie = SimpleCookie()
    cookie.load(captured["response"].headers["set-cookie"])
    stored = json.loads(oidc._STORE.get(f"session:{cookie[SESSION_COOKIE_NAME].value}"))
    assert stored == {"subject": "citizen-sub"}
    assert ACCESS_TOKEN not in json.dumps(stored)
    session = client.get("/api/login/session")
    assert session.status_code == 200
    assert session.json() == {"subject": "citizen-sub"}
    assert "jwtToken" not in session.json()


def test_callback_sends_client_secret_only_when_configured(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_OIDC_CLIENT_SECRET", CLIENT_SECRET)
    query = _start_query()
    assert CLIENT_SECRET not in client.get("/api/login/start", follow_redirects=False).headers.get("location", "")
    query = _start_query()
    captured = _callback(
        query,
        {"access_token": ACCESS_TOKEN, "id_token": _jwt({"sub": "citizen-sub"}), "expires_in": 90},
        secret=CLIENT_SECRET,
    )
    _assert_no_secrets(captured["response"], CLIENT_SECRET, ACCESS_TOKEN)


def test_cookie_secure_follows_flag_and_environment(monkeypatch):
    monkeypatch.setenv("REGISTER_ID_COOKIE_SECURE", "true")
    query = _start_query()
    captured = _callback(
        query,
        {"access_token": ACCESS_TOKEN, "id_token": _jwt({"sub": "citizen-sub"}), "expires_in": 90},
    )
    cookie = SimpleCookie()
    cookie.load(captured["response"].headers["set-cookie"])
    assert cookie[SESSION_COOKIE_NAME]["secure"] is True

    client.cookies.clear()
    oidc.reset_store()
    monkeypatch.setenv("ENVIRONMENT", "prod")
    monkeypatch.delenv("REGISTER_ID_COOKIE_SECURE", raising=False)
    captured = _callback(
        _start_query(),
        {"access_token": ACCESS_TOKEN, "id_token": _jwt({"sub": "citizen-sub"}), "expires_in": 90},
    )
    cookie = SimpleCookie()
    cookie.load(captured["response"].headers["set-cookie"])
    assert cookie[SESSION_COOKIE_NAME]["secure"] is True


def test_logout_deletes_server_session_and_cookie():
    query = _start_query()
    captured = _callback(
        query,
        {"access_token": ACCESS_TOKEN, "id_token": _jwt({"sub": "citizen-sub", "uin": "42"}), "expires_in": 90},
    )
    cookie = SimpleCookie()
    cookie.load(captured["response"].headers["set-cookie"])
    session_id = cookie[SESSION_COOKIE_NAME].value

    logout = client.post("/api/login/logout")
    assert logout.status_code == 200
    assert logout.json() == {"status": "logged_out"}
    _assert_no_secrets(logout, ACCESS_TOKEN)
    cleared = SimpleCookie()
    cleared.load(logout.headers["set-cookie"])
    assert cleared[SESSION_COOKIE_NAME]["max-age"] == "0"
    assert oidc._STORE.get(f"session:{session_id}") is None

    session = client.get("/api/login/session")
    assert session.status_code == 401
    assert "jwtToken" not in session.json()


def test_session_without_cookie_is_unauthorized():
    response = client.get("/api/login/session")
    assert response.status_code == 401


def test_callback_does_not_log_code_or_token(caplog):
    query = _start_query()
    id_token = _jwt({"sub": "citizen-sub"})
    with caplog.at_level(logging.DEBUG, logger="register_id.oidc"):
        captured = _callback(
            query,
            {"access_token": ACCESS_TOKEN, "id_token": id_token, "expires_in": 90},
        )
    assert captured["response"].status_code == 200
    assert AUTH_CODE not in caplog.text
    assert ACCESS_TOKEN not in caplog.text
    assert id_token not in caplog.text
    assert captured["data"]["code_verifier"] not in caplog.text


def test_unknown_state_does_not_exchange():
    with patch("register_id.oidc.requests.post") as post:
        response = client.get("/api/login/callback", params={"code": AUTH_CODE, "state": "missing"})
    post.assert_not_called()
    assert response.status_code == 400
    assert AUTH_CODE not in response.text


def test_token_endpoint_failure_hides_the_code():
    query = _start_query()

    def fake_post(url, data=None, timeout=None, allow_redirects=None):
        return _TokenResponse(401, {"error": "invalid_grant"})

    with patch("register_id.oidc.requests.post", side_effect=fake_post):
        response = client.get("/api/login/callback", params={"code": AUTH_CODE, "state": query["state"]})
    assert response.status_code == 502
    assert AUTH_CODE not in response.text
    assert "set-cookie" not in {name.lower() for name in response.headers}


def test_redis_is_used_when_configured_and_memory_is_not(monkeypatch):
    class FakeRedis:
        def __init__(self):
            self.store: dict[str, str] = {}

        def setex(self, key, ttl, value):
            self.store[key] = value

        def get(self, key):
            return self.store.get(key)

        def delete(self, key):
            self.store.pop(key, None)

        def close(self):
            return None

    fake = FakeRedis()
    monkeypatch.setenv("REDIS_URL", "redis://redis.internal:6379/0")
    monkeypatch.setattr(oidc, "_redis_client", lambda: fake)

    query = _start_query()
    assert oidc._STORE._memory._items == {}
    state_key = f"register-id:oidc:state:{query['state']}"
    assert state_key in fake.store
    pending = json.loads(fake.store[state_key])
    verifier = pending["verifier"]
    assert pending["return_to"] == "/login"
    assert _s256(verifier) == query["code_challenge"]

    captured = _callback(
        query,
        {"access_token": ACCESS_TOKEN, "id_token": _jwt({"sub": "citizen-sub", "uin": "9"}), "expires_in": 90},
    )
    assert captured["data"]["code_verifier"] == verifier
    assert state_key not in fake.store
    assert oidc._STORE._memory._items == {}
    session_keys = [key for key in fake.store if key.startswith("register-id:oidc:session:")]
    assert len(session_keys) == 1
    stored = json.loads(fake.store[session_keys[0]])
    assert stored == {"subject": "citizen-sub", "uin": "9"}
    assert all(ACCESS_TOKEN not in value for value in fake.store.values())
    _assert_no_secrets(captured["response"], ACCESS_TOKEN, verifier)

    session = client.get("/api/login/session")
    assert session.status_code == 200
    assert session.json() == {"subject": "citizen-sub", "uin": "9"}
    _assert_no_secrets(session, ACCESS_TOKEN)


def test_redis_outage_fails_start_without_memory_fallback(monkeypatch):
    monkeypatch.setenv("REDIS_URL", "redis://127.0.0.1:1/0")
    with pytest.raises(oidc.OidcStoreError, match="Redis"):
        oidc.begin_authorization()
    assert oidc._STORE._memory._items == {}
    response = client.get("/api/login/start", follow_redirects=False)
    assert response.status_code == 503
    assert "location" not in response.headers
    assert "Redis" in response.json()["detail"]
    assert oidc._STORE._memory._items == {}


def _desk_start_query(return_to: str = "/desk") -> dict[str, str]:
    response = client.get(
        "/api/desk/login/start",
        params={"return_to": return_to},
        follow_redirects=False,
    )
    assert response.status_code == 302
    parsed = urlparse(response.headers["location"])
    assert parsed.path == "/auth/realms/mosip/protocol/openid-connect/auth"
    query = parse_qs(parsed.query)
    return {key: values[0] for key, values in query.items()}


def _desk_callback(query: dict[str, str], payload: dict):
    captured: dict = {}

    def fake_post(url, data=None, timeout=None, allow_redirects=None):
        captured["url"] = url
        captured["data"] = dict(data or {})
        return _TokenResponse(200, payload)

    with patch("register_id.oidc.requests.post", side_effect=fake_post) as post:
        response = client.get(
            "/api/desk/login/callback",
            params={"code": AUTH_CODE, "state": query["state"]},
            follow_redirects=False,
        )
    assert post.call_count == 1
    assert captured["data"]["redirect_uri"] == "http://localhost:8000/api/desk/login/callback"
    captured["response"] = response
    return captured


def test_desk_start_uses_desk_redirect_and_safe_return():
    query = _desk_start_query("/admin")
    assert query["client_id"] == "register-id-public"
    assert query["redirect_uri"] == "http://localhost:8000/api/desk/login/callback"
    assert query["code_challenge_method"] == "S256"
    assert query["prompt"] == "login"
    unsafe = _desk_start_query("https://evil.example/phish")
    assert unsafe["state"] != query["state"]


def test_omitted_or_unsafe_desk_return_opens_staff():
    started = client.get("/api/desk/login/start", follow_redirects=False)
    omitted = {
        key: values[0]
        for key, values in parse_qs(urlparse(started.headers["location"]).query).items()
    }
    citizen = {
        "access_token": _jwt(
            {
                "sub": "citizen-sub",
                "email": "citizen@register.test",
                "realm_access": {"roles": ["citizen"]},
            }
        ),
        "id_token": _jwt({"sub": "citizen-sub"}),
        "expires_in": 90,
    }
    denied = _desk_callback(omitted, citizen)
    assert denied["response"].headers["location"] == "/staff?notice=role"

    unsafe = _desk_start_query("https://evil.example/phish")
    phish = _desk_callback(unsafe, citizen)
    assert phish["response"].headers["location"] == "/staff?notice=role"

    logout = client.post("/api/desk/logout")
    assert any(
        "register_id_desk_return" in cookie and "/staff" in cookie
        for cookie in logout.headers.get_list("set-cookie")
    )


def test_desk_login_returns_to_the_staff_gate():
    query = _desk_start_query("/staff")
    access = _jwt(
        {
            "sub": "admin-sub",
            "email": "admin@register.test",
            "realm_access": {"roles": ["admin"]},
        }
    )
    captured = _desk_callback(
        query,
        {
            "access_token": access,
            "id_token": _jwt({"sub": "admin-sub", "email": "admin@register.test"}),
            "expires_in": 90,
        },
    )
    assert captured["response"].status_code == 302
    assert captured["response"].headers["location"] == "/staff"

    refused = _desk_start_query("/staff")
    citizen = _jwt(
        {
            "sub": "citizen-sub",
            "email": "citizen@register.test",
            "realm_access": {"roles": ["citizen"]},
        }
    )
    denied = _desk_callback(
        refused,
        {
            "access_token": citizen,
            "id_token": _jwt({"sub": "citizen-sub"}),
            "expires_in": 90,
        },
    )
    assert denied["response"].headers["location"] == "/staff?notice=role"

    logout = client.post("/api/desk/logout", params={"return_to": "/staff"})
    assert any(
        "register_id_desk_return" in cookie and "/staff" in cookie
        for cookie in logout.headers.get_list("set-cookie")
    )


def test_desk_callback_sets_cookie_and_authorizes_citizens(monkeypatch):
    monkeypatch.setenv("REGISTER_ID_OPERATOR_TOKEN", "")
    query = _desk_start_query("/admin")
    access = _jwt(
        {
            "sub": "officer-sub",
            "email": "officer.desk@register.test",
            "preferred_username": "officer.desk@register.test",
            "realm_access": {"roles": ["officer", "offline_access"]},
        }
    )
    id_token = _jwt({"sub": "officer-sub", "email": "officer.desk@register.test"})
    captured = _desk_callback(
        query,
        {
            "access_token": access,
            "id_token": id_token,
            "expires_in": 120,
        },
    )
    response = captured["response"]
    assert response.status_code == 302
    assert response.headers["location"] == "/admin"
    _assert_no_secrets(response, ACCESS_TOKEN, AUTH_CODE, access)

    cookie = SimpleCookie()
    cookie.load(response.headers["set-cookie"])
    morsel = cookie[DESK_SESSION_COOKIE_NAME]
    assert morsel["httponly"] is True
    stored = json.loads(oidc._STORE.get(f"desk-session:{morsel.value}"))
    assert stored == {
        "subject": "officer-sub",
        "email": "officer.desk@register.test",
        "role": "officer",
        "return_to": "/admin",
    }
    assert id_token not in stored.values()
    assert access not in stored.values()

    session = client.get("/api/desk/session")
    assert session.status_code == 200
    assert session.json() == {"role": "officer", "actor": "officer.desk@register.test"}

    denied = client.get("/api/staff")
    assert denied.status_code == 403

    logout = client.post("/api/desk/logout", params={"return_to": "/admin"})
    assert logout.status_code == 200
    end_session = urlparse(logout.json()["endSession"])
    end_query = {key: values[0] for key, values in parse_qs(end_session.query).items()}
    assert end_session.path == "/auth/realms/mosip/protocol/openid-connect/logout"
    assert end_query["client_id"] == "register-id-public"
    assert end_query["post_logout_redirect_uri"] == "http://localhost:8000/api/desk/login/callback"
    assert "id_token_hint" not in end_query
    assert any(
        "register_id_desk_return" in cookie and "/admin" in cookie
        for cookie in logout.headers.get_list("set-cookie")
    )
    returned = client.get("/api/desk/login/callback", follow_redirects=False)
    assert returned.status_code == 302
    assert returned.headers["location"] == "/admin"
    assert id_token not in logout.json()["endSession"]
    assert access not in logout.json()["endSession"]
    assert client.get("/api/desk/session").status_code == 401

    again = client.get(
        "/api/desk/login/callback",
        params={"code": "second-code", "state": query["state"]},
        follow_redirects=False,
    )
    assert again.status_code == 302
    assert again.headers["location"] == "/staff?notice=expired"


def test_repeat_desk_callback_returns_to_the_stored_path():
    query = _desk_start_query("/desk")
    access = _jwt(
        {
            "sub": "admin-sub",
            "email": "admin@register.test",
            "realm_access": {"roles": ["admin"]},
        }
    )
    _desk_callback(
        query,
        {"access_token": access, "id_token": _jwt({"sub": "admin-sub"}), "expires_in": 90},
    )
    again = client.get(
        "/api/desk/login/callback",
        params={"code": "second-code", "state": query["state"]},
        follow_redirects=False,
    )
    assert again.status_code == 302
    assert again.headers["location"] == "/desk"
    assert "set-cookie" not in {key.lower() for key in again.headers}

    officer = _desk_start_query("/admin")
    _desk_callback(
        officer,
        {
            "access_token": _jwt(
                {
                    "sub": "officer-sub",
                    "email": "officer@register.test",
                    "realm_access": {"roles": ["officer"]},
                }
            ),
            "id_token": _jwt({"sub": "officer-sub"}),
            "expires_in": 90,
        },
    )
    officer_again = client.get(
        "/api/desk/login/callback",
        params={"code": "second-code", "state": officer["state"]},
        follow_redirects=False,
    )
    assert officer_again.status_code == 302
    assert officer_again.headers["location"] == "/admin"


def test_desk_callback_requires_officer_or_admin_role():
    query = _desk_start_query()
    access = _jwt(
        {
            "sub": "citizen-sub",
            "email": "citizen@register.test",
            "realm_access": {"roles": ["citizen"]},
        }
    )
    captured = _desk_callback(
        query,
        {"access_token": access, "id_token": _jwt({"sub": "citizen-sub"}), "expires_in": 90},
    )
    response = captured["response"]
    assert response.status_code == 302
    assert response.headers["location"] == "/desk?notice=role"
    assert DESK_SESSION_COOKIE_NAME not in response.headers.get("set-cookie", "")


def test_desk_prefers_admin_when_both_roles_present():
    query = _desk_start_query()
    access = _jwt(
        {
            "sub": "admin-sub",
            "email": "admin@register.test",
            "realm_access": {"roles": ["officer", "admin"]},
        }
    )
    captured = _desk_callback(
        query,
        {
            "access_token": access,
            "id_token": _jwt({"sub": "admin-sub", "email": "admin@register.test"}),
            "expires_in": 90,
        },
    )
    assert captured["response"].status_code == 302
    session = client.get("/api/desk/session")
    assert session.status_code == 200
    assert session.json()["role"] == "admin"


def test_desk_names_staff_by_uin_even_when_they_have_an_email():
    """The Admin page finds an admin's own row by UIN, so the UIN must win over the email."""
    query = _desk_start_query()
    claims = {"sub": "admin-sub", "uin": "4691579856", "email": "khin@example.org",
              "preferred_username": "4691579856", "realm_access": {"roles": ["admin"]}}
    _desk_callback(query, {"access_token": _jwt(claims), "id_token": _jwt(claims), "expires_in": 90})
    session = client.get("/api/desk/session")
    assert session.json() == {"role": "admin", "actor": "4691579856"}


def test_citizen_login_asks_keycloak_for_a_fresh_login():
    assert _start_query()["prompt"] == "login"


@pytest.mark.parametrize(("asked", "landing"), [("/id", "/id"), ("/login", "/login"), ("https://evil.example/", "/login"), ("/admin", "/login")])
def test_citizen_login_returns_only_to_known_pages(asked, landing):
    response = client.get("/api/login/start", params={"return": asked}, follow_redirects=False)
    query = {key: values[0] for key, values in parse_qs(urlparse(response.headers["location"]).query).items()}
    with patch(
        "register_id.oidc.requests.post",
        return_value=_TokenResponse(200, {"access_token": ACCESS_TOKEN, "id_token": _jwt({"sub": "s", "uin": "9"}), "expires_in": 90}),
    ):
        returned = client.get(
            "/api/login/callback",
            params={"code": AUTH_CODE, "state": query["state"]},
            headers={"accept": "text/html"},
            follow_redirects=False,
        )
    assert returned.status_code == 302
    assert returned.headers["location"] == landing


def _signed_in(uin: str | None) -> None:
    claims = {"sub": "citizen-sub"}
    if uin:
        claims["uin"] = uin
    _callback(_start_query(), {"access_token": ACCESS_TOKEN, "id_token": _jwt(claims), "expires_in": 90})


def test_my_details_needs_a_login():
    response = client.get("/api/me")
    assert response.status_code == 401


def test_my_details_use_the_session_uin_only(monkeypatch, tmp_path):
    monkeypatch.setenv("FILE_STORE", "1")
    monkeypatch.setenv("LOG_DIR", str(tmp_path))
    asked: list[str] = []

    class FakeIdRepo:
        def get_details(self, uin):
            asked.append(uin)
            return {"UIN": uin, "fullName": "Ada Lovelace", "dateOfBirth": "1994/04/04", "city": "Bangkok"}

    monkeypatch.setattr("register_id.oidc_routes.get_idrepo_client", lambda: FakeIdRepo())
    _signed_in("4691579856")
    response = client.get("/api/me", params={"uin": "1111111111"})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    assert asked == ["4691579856"]
    body = response.json()
    assert body["uin"] == "4691579856"
    assert body["details"]["fullName"] == "Ada Lovelace"
    assert body["details"]["city"] == "Bangkok"
    # My activity opens with this grant: the face check ran on the Keycloak page.
    from register_id.activity_grant import resolve_grant

    assert resolve_grant(body["activityToken"]) == "4691579856"


def test_my_details_for_an_account_with_no_uin():
    _signed_in(None)
    response = client.get("/api/me")
    assert response.status_code == 200
    assert response.json() == {"uin": None, "details": None}


REFRESH_TOKEN = "keycloak-refresh-token-do-not-leak"


def _login_with_logout(path: str, start: str, payload: dict, logout_status: int | Exception):
    started = client.get(start, follow_redirects=False)
    state = parse_qs(urlparse(started.headers["location"]).query)["state"][0]
    calls: list[tuple[str, dict]] = []

    def fake_post(url, data=None, timeout=None, allow_redirects=None):
        calls.append((url, dict(data or {})))
        if url.endswith("/logout"):
            if isinstance(logout_status, Exception):
                raise logout_status
            return _TokenResponse(logout_status, {})
        return _TokenResponse(200, payload)

    with patch("register_id.oidc.requests.post", side_effect=fake_post):
        response = client.get(path, params={"code": AUTH_CODE, "state": state}, follow_redirects=False)
    return response, calls


def test_citizen_login_ends_the_keycloak_session_so_the_next_person_can_log_in():
    payload = {
        "access_token": _jwt({"sub": "citizen-sub", "uin": "8403510612"}),
        "refresh_token": REFRESH_TOKEN,
        "expires_in": 300,
    }
    response, calls = _login_with_logout("/api/login/callback", "/api/login/start", payload, 204)
    assert SESSION_COOKIE_NAME in response.headers.get("set-cookie", "")
    assert [url for url, _ in calls] == [
        "http://keycloak.test/auth/realms/mosip/protocol/openid-connect/token",
        "http://keycloak.test/auth/realms/mosip/protocol/openid-connect/logout",
    ]
    assert calls[1][1] == {"client_id": "register-id-public", "refresh_token": REFRESH_TOKEN}
    _assert_no_secrets(response, REFRESH_TOKEN, ACCESS_TOKEN)


def test_desk_login_ends_the_keycloak_session_too():
    payload = {
        "access_token": _jwt({"sub": "staff-sub", "uin": "4691579856", "realm_access": {"roles": ["admin"]}}),
        "refresh_token": REFRESH_TOKEN,
        "expires_in": 300,
    }
    response, calls = _login_with_logout("/api/desk/login/callback", "/api/desk/login/start?return_to=/admin", payload, 204)
    assert DESK_SESSION_COOKIE_NAME in response.headers.get("set-cookie", "")
    assert calls[-1][0].endswith("/protocol/openid-connect/logout")
    assert calls[-1][1]["refresh_token"] == REFRESH_TOKEN


def test_a_refused_staff_login_still_ends_the_keycloak_session():
    # A citizen with no staff role on the Staff page is refused, but Keycloak must
    # not keep them signed in, or the next person on this browser cannot log in.
    payload = {
        "access_token": _jwt({"sub": "citizen-sub", "uin": "3612796083", "realm_access": {"roles": []}}),
        "refresh_token": REFRESH_TOKEN,
        "expires_in": 300,
    }
    response, calls = _login_with_logout("/api/desk/login/callback", "/api/desk/login/start?return_to=/admin", payload, 204)
    assert DESK_SESSION_COOKIE_NAME not in response.headers.get("set-cookie", "")
    assert calls[-1][0].endswith("/protocol/openid-connect/logout")
    assert calls[-1][1]["refresh_token"] == REFRESH_TOKEN


@pytest.mark.parametrize("failure", [500, oidc.requests.ConnectionError("down")])
def test_a_failed_keycloak_logout_does_not_block_the_login(failure, caplog):
    payload = {
        "access_token": _jwt({"sub": "citizen-sub", "uin": "8403510612"}),
        "refresh_token": REFRESH_TOKEN,
        "expires_in": 300,
    }
    with caplog.at_level(logging.WARNING, logger="register_id.oidc"):
        response, calls = _login_with_logout("/api/login/callback", "/api/login/start", payload, failure)
    assert SESSION_COOKIE_NAME in response.headers.get("set-cookie", "")
    assert len(calls) == 2
    assert "session stays open" in caplog.text
    assert REFRESH_TOKEN not in caplog.text
