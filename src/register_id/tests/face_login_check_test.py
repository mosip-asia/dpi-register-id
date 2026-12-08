"""Server-to-server face check for the Keycloak plug-in (scan on the Keycloak login page)."""

import pytest
from fastapi.testclient import TestClient

from project.web import app
from register_id.idrepo_client import IDRepoClient
from register_id.keycloak import CitizenLoginLookup
from register_id.locks import set_locked
from register_id.login_code import FACE_LOGIN_HEADER, reset_redeem_window
from register_id.tests.face_descriptor_test import _challenge, _descriptor, _liveness, _noisy, _seed_gallery

client = TestClient(app)
SECRET = "test-face-secret"


class FakeKeycloak:
    def __init__(self, status: str = "ready", enabled: bool | None = None) -> None:
        self.status = status
        self.enabled = enabled

    def citizen_login_username(self, uin: str) -> CitizenLoginLookup:
        return CitizenLoginLookup(self.status, uin if self.status == "ready" else None)

    def login_enabled(self, uin: str) -> bool | None:
        return self.enabled


@pytest.fixture
def gallery(monkeypatch: pytest.MonkeyPatch, tmp_path):
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("FACE_LOGIN_REDEEM_SECRET", SECRET)
    reset_redeem_window()
    local = IDRepoClient(base_url="http://127.0.0.1:9", enable_inprocess_fallback=True)
    monkeypatch.setattr("register_id.api.get_idrepo_client", lambda: local)
    monkeypatch.setattr("register_id.api.get_keycloak_client", lambda: FakeKeycloak())
    return local


def _check(uin: str, probe: list[float], secret: str | None = SECRET, **extra):
    headers = {FACE_LOGIN_HEADER: secret} if secret is not None else {}
    body = {"uin": uin, "probeDescriptor": probe, "liveness": _liveness(_challenge("check")), **extra}
    return client.post("/api/login/face/check", headers=headers, json=body)


def test_a_matching_face_is_accepted_for_its_uin(gallery):
    uin = "7300000001"
    base = _descriptor(11)
    _seed_gallery(gallery, uin, [base, _noisy(base, 12)])
    response = _check(uin, _noisy(base, 13))
    assert response.status_code == 200
    assert response.json() == {"accepted": True, "username": uin}
    assert response.headers["cache-control"] == "no-store"
    assert "loginCode" not in response.text


def test_another_persons_face_is_refused(gallery):
    owner, other = "7300000002", "7300000003"
    _seed_gallery(gallery, owner, [_descriptor(21)])
    _seed_gallery(gallery, other, [_descriptor(22)])
    response = _check(owner, _noisy(_descriptor(22), 23))
    assert response.status_code == 200
    assert response.json()["accepted"] is False
    assert "username" not in response.json()


def test_a_missing_or_wrong_secret_checks_nothing(gallery):
    uin = "7300000004"
    base = _descriptor(31)
    _seed_gallery(gallery, uin, [base])
    for secret in (None, "not-the-secret"):
        response = _check(uin, _noisy(base, 32), secret=secret)
        assert response.status_code == 401
        assert response.json() == {"accepted": False}


def test_an_extra_field_is_refused(gallery):
    uin = "7300000005"
    base = _descriptor(41)
    _seed_gallery(gallery, uin, [base])
    response = _check(uin, _noisy(base, 42), attempt="a" * 43)
    assert response.status_code == 400
    assert response.json()["accepted"] is False


def test_unknown_locked_and_turned_off_logins_are_refused(gallery, monkeypatch):
    assert _check("7300000099", _descriptor(51)).json() == {"accepted": False, "message": "No ID with that number."}

    locked = "7300000006"
    base = _descriptor(52)
    _seed_gallery(gallery, locked, [base])
    set_locked(locked, True)
    body = _check(locked, _noisy(base, 53)).json()
    assert body["accepted"] is False
    assert body["message"]

    off = "7300000007"
    _seed_gallery(gallery, off, [base])
    monkeypatch.setattr("register_id.api.get_keycloak_client", lambda: FakeKeycloak(enabled=False))
    assert _check(off, _noisy(base, 54)).json() == {"accepted": False, "message": "Login is turned off for this ID."}


def test_a_realm_user_that_is_not_ready_is_refused(gallery, monkeypatch):
    uin = "7300000008"
    base = _descriptor(61)
    _seed_gallery(gallery, uin, [base])
    monkeypatch.setattr("register_id.api.get_keycloak_client", lambda: FakeKeycloak(status="rejected"))
    assert _check(uin, _noisy(base, 62)).json()["accepted"] is False


def test_face_checks_have_their_own_larger_limit():
    from register_id.login_code import allow_face_check, allow_redeem

    reset_redeem_window()
    assert all(allow_face_check("10.0.0.9", now=100.0) for _ in range(300))
    assert allow_face_check("10.0.0.9", now=100.0) is False
    # Redeems from the same Keycloak are counted apart.
    assert allow_redeem("10.0.0.9", now=100.0) is True
    assert allow_face_check("10.0.0.9", now=161.0) is True
