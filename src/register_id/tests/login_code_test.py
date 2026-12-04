"""One-time face-login codes. The activity grant and the desk password stay separate."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from project.web import app
from register_id.idrepo_client import IDRepoClient
from register_id.keycloak import CitizenLoginLookup
from register_id.locks import set_locked
from register_id.login_code import (
    FACE_LOGIN_HEADER,
    LOGIN_CODE_TTL_SECONDS,
    face_return_allowed,
    issue_code,
    redeem_code,
    reset_redeem_window,
    secret_ok,
)
from register_id.tests.api_test import _head_sweep_views, _sweep_challenge
from register_id.tests.conftest import enroll_headers
from register_id.tests.face_descriptor_test import (
    _challenge,
    _consent,
    _descriptor,
    _image,
    _liveness,
    _noisy,
    _seed_gallery,
)

client = TestClient(app)
ATTEMPT = "a" * 43
SECRET = "test-face-secret"


class MemoryStore:
    def __init__(self) -> None:
        self.rows: dict = {}

    def load(self) -> dict:
        return json.loads(json.dumps(self.rows))

    def save(self, rows: dict) -> None:
        self.rows = json.loads(json.dumps(rows))


class ReadyKeycloak:
    def citizen_login_username(self, uin: str) -> CitizenLoginLookup:
        return CitizenLoginLookup("ready", uin)


class RejectedKeycloak:
    def citizen_login_username(self, uin: str) -> CitizenLoginLookup:
        return CitizenLoginLookup("rejected")


@pytest.fixture
def codes(monkeypatch: pytest.MonkeyPatch, tmp_path):
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("FACE_LOGIN_REDEEM_SECRET", SECRET)
    monkeypatch.setenv("KEYCLOAK_PUBLIC_URL", "http://localhost:8080")
    monkeypatch.setenv("KEYCLOAK_REALM", "mosip")
    reset_redeem_window()
    local = IDRepoClient(base_url="http://127.0.0.1:9", enable_inprocess_fallback=True)
    monkeypatch.setattr("register_id.api.get_idrepo_client", lambda: local)
    monkeypatch.setattr("register_id.oidc_routes.get_keycloak_client", lambda: ReadyKeycloak())
    return local


def _face(uin: str, probe: list[float], attempt: str = ATTEMPT, challenge_id: str | None = None):
    return client.post(
        "/api/login/face",
        json={
            "uin": uin,
            "attempt": attempt,
            "probeDescriptor": probe,
            "liveness": _liveness(challenge_id or _challenge("check")),
        },
    )


def _redeem(code: str, uin: str, attempt: str = ATTEMPT, secret: str | None = SECRET):
    headers = {}
    if secret is not None:
        headers[FACE_LOGIN_HEADER] = secret
    return client.post(
        "/api/login/code/redeem",
        headers=headers,
        json={"code": code, "attempt": attempt, "uin": uin},
    )


def test_code_is_stored_as_a_hash_and_redeems_once():
    store = MemoryStore()
    code = issue_code("1234567890", ATTEMPT, store=store, now=100.0)
    assert code not in json.dumps(store.rows)
    assert len(next(iter(store.rows))) == 64
    assert redeem_code(code, "1234567890", ATTEMPT, store=store, now=100.0) is True
    assert store.rows == {}
    assert redeem_code(code, "1234567890", ATTEMPT, store=store, now=101.0) is False


def test_expired_wrong_attempt_and_wrong_uin_do_not_redeem():
    store = MemoryStore()
    code = issue_code("1234567890", ATTEMPT, store=store, now=100.0)
    assert redeem_code(code, "1234567890", ATTEMPT, store=store, now=100.0 + LOGIN_CODE_TTL_SECONDS) is False
    fresh = issue_code("1234567890", ATTEMPT, store=store, now=300.0)
    assert redeem_code(fresh, "1234567890", "b" * 43, store=store, now=300.0) is False
    assert redeem_code(fresh, "9999999999", ATTEMPT, store=store, now=300.0) is False
    assert redeem_code(fresh, "1234567890", ATTEMPT, store=store, now=300.0) is True


def test_secret_must_match_and_an_empty_secret_never_matches(monkeypatch):
    monkeypatch.setenv("FACE_LOGIN_REDEEM_SECRET", SECRET)
    assert secret_ok(SECRET) is True
    assert secret_ok("other-secret") is False
    assert secret_ok(None) is False
    monkeypatch.setenv("FACE_LOGIN_REDEEM_SECRET", "  ")
    assert secret_ok(SECRET) is False


def test_return_url_must_be_this_realms_login_action(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_PUBLIC_URL", "http://localhost:8080")
    monkeypatch.setenv("KEYCLOAK_REALM", "mosip")
    good = "http://localhost:8080/realms/mosip/login-actions/authenticate?session_code=abc"
    assert face_return_allowed(good) is True
    assert face_return_allowed("http://localhost:8080/realms/mosip/protocol/openid-connect/auth") is False
    assert face_return_allowed("https://localhost:8080/realms/mosip/login-actions/authenticate") is False
    assert face_return_allowed("http://evil.example/realms/mosip/login-actions/authenticate") is False
    assert face_return_allowed("http://localhost:8080/realms/other/login-actions/authenticate") is False


def test_descriptor_match_issues_a_code_and_authenticate_does_not(codes):
    uin = "7200000001"
    base = _descriptor(49)
    _seed_gallery(codes, uin, [base, _noisy(base, 50)])
    checked = client.post(
        "/api/authenticate",
        json={"uin": uin, "probeDescriptor": _noisy(base, 51), "liveness": _liveness(_challenge("check"))},
    )
    assert checked.status_code == 200
    assert "loginCode" not in checked.json()

    body = _face(uin, _noisy(base, 52)).json()
    assert body["isFaceMatch"] is True
    assert body["compared"] is True
    assert body["loginCode"]
    assert body["activityToken"]
    code = body["loginCode"]
    log_dir = Path(__import__("os").environ["LOG_DIR"])
    blob = "\n".join(path.read_text(encoding="utf-8") for path in log_dir.rglob("*") if path.is_file())
    assert code not in blob
    redeem = _redeem(code, uin)
    assert redeem.status_code == 200
    assert redeem.json() == {"username": uin}
    assert code not in redeem.text
    assert _redeem(code, uin).status_code == 401


def test_sweep_and_hash_only_do_not_issue_a_code(codes):
    uin = "7200000002"
    enrolled = client.post(
        "/api/enroll",
        headers=enroll_headers(),
        json={
            "fullName": "Hash Only",
            "email": "hash-login@citizen.asia",
            "faceImage": _image(f"hash-login-{uin}"),
            "consent": _consent(),
        },
    )
    assert enrolled.status_code == 200
    issued = enrolled.json()["uin"]
    hashed = _face(issued, _descriptor(80)).json()
    assert hashed["compared"] is False
    assert hashed["isFaceMatch"] is False
    assert hashed["loginCode"] is None

    _seed_gallery(codes, uin, [_descriptor(81)])
    sweep = client.post(
        "/api/login/face",
        json={
            "uin": uin,
            "attempt": ATTEMPT,
            "liveViews": _head_sweep_views("login-sweep"),
            "livenessScore": 0.0,
            "livenessPassed": False,
            "challengeId": _sweep_challenge(),
        },
    )
    assert sweep.status_code == 200
    body = sweep.json()
    assert body["sweepAccepted"] is True
    assert body["isFaceMatch"] is False
    assert body["loginCode"] is None


def test_locked_and_disabled_logins_issue_no_code(codes, monkeypatch):
    locked = "7200000003"
    base = _descriptor(61)
    _seed_gallery(codes, locked, [base])
    set_locked(locked, True)
    denied = _face(locked, _noisy(base, 62))
    assert denied.status_code == 423
    assert "loginCode" not in denied.text

    disabled = "7200000004"
    _seed_gallery(codes, disabled, [base])
    monkeypatch.setattr(
        "register_id.keycloak.KeycloakBridgeClient.login_enabled",
        lambda self, uin: False if uin == disabled else None,
    )
    body = _face(disabled, _noisy(base, 63)).json()
    assert body["isFaceMatch"] is True
    assert body["loginCode"] is None


def test_redeem_rejects_a_missing_or_wrong_secret_and_a_staff_user(codes, monkeypatch):
    uin = "7200000005"
    base = _descriptor(70)
    _seed_gallery(codes, uin, [base])
    code = _face(uin, _noisy(base, 71)).json()["loginCode"]
    missing = _redeem(code, uin, secret=None)
    assert missing.status_code == 401
    assert code not in missing.text
    assert missing.json()["detail"] == "login code was not accepted"
    wrong = _redeem(code, uin, secret="not-the-secret")
    assert wrong.status_code == 401
    assert wrong.json() == missing.json()

    monkeypatch.setattr("register_id.oidc_routes.get_keycloak_client", lambda: RejectedKeycloak())
    rejected = _redeem(code, uin)
    assert rejected.status_code == 401
    assert rejected.json() == missing.json()
    assert "username" not in rejected.json()


def test_redeem_is_rate_limited(codes):
    for _ in range(30):
        response = _redeem("not-a-real-code", "7200000006", secret="not-the-secret")
        assert response.status_code == 401
    limited = _redeem("not-a-real-code", "7200000006", secret="not-the-secret")
    assert limited.status_code == 429
    assert limited.headers["cache-control"] == "no-store"


def test_face_target_rejects_a_foreign_return(codes):
    allowed = client.get(
        "/api/login/face/target",
        params={"return": "http://localhost:8080/realms/mosip/login-actions/authenticate?session_code=abc"},
    )
    assert allowed.status_code == 200
    assert allowed.headers["cache-control"] == "no-store"
    foreign = client.get(
        "/api/login/face/target",
        params={"return": "https://evil.example/realms/mosip/login-actions/authenticate"},
    )
    assert foreign.status_code == 400


def test_plugin_sources_do_not_administer_keycloak():
    root = Path(__file__).resolve().parents[3] / "keycloak" / "face-login"
    text = "\n".join(
        path.read_text(encoding="utf-8")
        for path in root.rglob("*")
        if path.suffix in {".java", ".xml"} and "target" not in path.parts
    )
    assert "keycloak-admin-client" not in text
    for banned in ("resetPassword", "setRealmRole", "grantRole", "admin/realms"):
        assert banned not in text
