"""Live functional integration tests against a running real MOSIP 1.2.0.1 stack.

Opt-in: skipped automatically unless MOSIP_STACK_URL is set (for example:
    MOSIP_STACK_URL=http://localhost:8000 uv run pytest tests/mosip_stack_test.py -v
)."""

from __future__ import annotations

import base64
import os
import secrets
import time

import pytest
import requests

from register_id.cbeff import BLANK_FACE_JPEG

STACK_URL = os.getenv("MOSIP_STACK_URL", "").strip().rstrip("/")
IDREPO_HEALTH_URL = os.getenv(
    "MOSIP_IDREPO_HEALTH_URL",
    "http://localhost:8081/idrepository/v1/identity/actuator/health",
).strip()
KEYCLOAK_URL = os.getenv("MOSIP_KEYCLOAK_URL", "http://localhost:8080/auth").strip().rstrip("/")
KEYCLOAK_REALM = os.getenv("MOSIP_KEYCLOAK_REALM", "mosip").strip() or "mosip"

pytestmark = pytest.mark.skipif(
    not STACK_URL,
    reason="Set MOSIP_STACK_URL (e.g. http://localhost:8000) to run live MOSIP stack tests",
)

_FACE_DATA_URL = "data:image/jpeg;base64," + base64.b64encode(BLANK_FACE_JPEG).decode("ascii")
_SWEEP_YAWS = [-0.6, -0.29, 0.0, 0.29, 0.6]


def _challenge(purpose: str) -> str:
    resp = requests.post(
        f"{STACK_URL}/api/face/challenge",
        json={"purpose": purpose},
        timeout=15,
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["challengeId"])


def _enroll_ticket() -> str:
    resp = requests.post(f"{STACK_URL}/api/enroll/ticket", timeout=15)
    assert resp.status_code == 200, resp.text
    return str(resp.json()["ticket"])


def _descriptor(value: float) -> list[float]:
    return [value] * 128


def test_gateway_health_and_readiness() -> None:
    health = requests.get(f"{STACK_URL}/health", timeout=10)
    assert health.status_code == 200, health.text
    assert health.json()["status"] == "ok"

    ready = requests.get(f"{STACK_URL}/ready", timeout=10)
    assert ready.status_code == 200, ready.text
    body = ready.json()
    assert body["status"] == "ok"
    assert body["checks"] == {"redis": "ok", "config": "ok"}


def test_real_mosip_idrepo_actuator_health() -> None:
    resp = requests.get(IDREPO_HEALTH_URL, timeout=15)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "UP"
    # Real Spring Boot MOSIP IDRepo exposes actuator db details; the Python mock does not.
    assert body["details"]["db"]["status"] == "UP"


def test_keycloak_mosip_realm_and_oidc_login_start() -> None:
    oidc_cfg = requests.get(
        f"{KEYCLOAK_URL}/realms/{KEYCLOAK_REALM}/.well-known/openid-configuration",
        timeout=15,
    )
    assert oidc_cfg.status_code == 200, oidc_cfg.text
    cfg = oidc_cfg.json()
    assert cfg.get("token_endpoint")
    assert cfg.get("jwks_uri")

    login_start = requests.get(
        f"{STACK_URL}/api/login/start",
        params={"return": "/id"},
        allow_redirects=False,
        timeout=15,
    )
    assert login_start.status_code == 302, login_start.text
    location = login_start.headers.get("Location", "")
    assert "/protocol/openid-connect/auth" in location
    assert "prompt=login" in location


def test_enroll_lookup_authenticate_and_activity_end_to_end() -> None:
    ticket = _enroll_ticket()
    enroll_challenge = _challenge("enroll")
    gallery_vec = _descriptor(0.05)

    enroll_payload = {
        "fullName": "Stack Smoke Citizen",
        "email": "stack.smoke@example.org",
        "gender": "Female",
        "dateOfBirth": "1990-01-01",
        "phone": "9876543210",
        "addressLine1": "123 Test Road",
        "addressLine2": "Suite 1",
        "addressLine3": "District",
        "region": "Central",
        "province": "Bangkok",
        "city": "Pathum Wan",
        "zone": "Zone 1",
        "postalCode": "10330",
        "referenceIdentityNumber": "1234567890",
        "faceImage": _FACE_DATA_URL,
        "faceDescriptors": [gallery_vec],
        "liveness": {
            "challengeId": enroll_challenge,
            "engine": "face-api-128",
            "blinkCount": 2,
            "sweepYaws": _SWEEP_YAWS,
        },
        "consent": {
            "accepted": True,
            "purpose": "MOSIP stack functional verification",
            "acceptedAt": time.time(),
            "language": "eng",
        },
    }

    enroll_resp = requests.post(
        f"{STACK_URL}/api/enroll",
        headers={"X-Enroll-Ticket": ticket},
        json=enroll_payload,
        timeout=30,
    )
    assert enroll_resp.status_code == 200, enroll_resp.text
    enrolled = enroll_resp.json()
    assert enrolled["status"] == "SUCCESS"
    assert enrolled["backend"] == "mosip-idrepo-rest"
    assert enrolled["cbeffGenerated"] is True
    assert enrolled["recordStatus"] == "biometric"
    assert enrolled["loginReady"] is True

    uin = str(enrolled["uin"])
    assert len(uin) == 10 and uin.isdigit()

    # Replaying the single-use enrollment ticket is rejected.
    replay_resp = requests.post(
        f"{STACK_URL}/api/enroll",
        headers={"X-Enroll-Ticket": ticket},
        json=enroll_payload,
        timeout=15,
    )
    assert replay_resp.status_code == 409, replay_resp.text

    # Prove lookup finds the enrolled UIN and rejects an unknown one.
    found_resp = requests.post(f"{STACK_URL}/api/prove/lookup", json={"uin": uin}, timeout=15)
    assert found_resp.status_code == 200, found_resp.text
    assert found_resp.json()["found"] is True

    missing_resp = requests.post(
        f"{STACK_URL}/api/prove/lookup", json={"uin": "0000000000"}, timeout=15
    )
    assert missing_resp.status_code == 200, missing_resp.text
    assert missing_resp.json()["found"] is False

    # 1:1 face check on /api/authenticate succeeds without issuing an activityToken.
    match_challenge = _challenge("check")
    match_resp = requests.post(
        f"{STACK_URL}/api/authenticate",
        json={
            "uin": uin,
            "probeDescriptor": _descriptor(0.055),
            "liveness": {
                "challengeId": match_challenge,
                "engine": "face-api-128",
                "blinkCount": 1,
                "sweepYaws": _SWEEP_YAWS,
            },
        },
        timeout=30,
    )
    assert match_resp.status_code == 200, match_resp.text
    match_body = match_resp.json()
    assert match_body["status"] == "SUCCESS"
    assert match_body["verified"] is True
    assert match_body["isFaceMatch"] is True
    assert match_body["compared"] is True
    assert match_body["euclideanDistance"] < 0.5
    assert match_body.get("activityToken") is None

    # /api/login/face with a matching descriptor issues both loginCode and activityToken.
    login_challenge = _challenge("check")
    login_resp = requests.post(
        f"{STACK_URL}/api/login/face",
        json={
            "uin": uin,
            "attempt": secrets.token_urlsafe(32),
            "probeDescriptor": _descriptor(0.055),
            "liveness": {
                "challengeId": login_challenge,
                "engine": "face-api-128",
                "blinkCount": 1,
                "sweepYaws": _SWEEP_YAWS,
            },
        },
        timeout=30,
    )
    assert login_resp.status_code == 200, login_resp.text
    login_body = login_resp.json()
    assert login_body["status"] == "SUCCESS"
    assert login_body["isFaceMatch"] is True
    assert login_body["compared"] is True
    assert isinstance(login_body.get("loginCode"), str) and login_body["loginCode"]
    activity_token = login_body.get("activityToken")
    assert isinstance(activity_token, str) and activity_token

    # Reusing the same challenge fails liveness and does not issue a token.
    reused_resp = requests.post(
        f"{STACK_URL}/api/authenticate",
        json={
            "uin": uin,
            "probeDescriptor": _descriptor(0.055),
            "liveness": {
                "challengeId": match_challenge,
                "engine": "face-api-128",
                "blinkCount": 1,
                "sweepYaws": _SWEEP_YAWS,
            },
        },
        timeout=15,
    )
    assert reused_resp.status_code == 200, reused_resp.text
    reused_body = reused_resp.json()
    assert reused_body["verified"] is False
    assert reused_body["livenessPassed"] is False
    assert reused_body.get("activityToken") is None

    # A distant probe descriptor fails face matching and issues no activityToken.
    mismatch_challenge = _challenge("check")
    mismatch_resp = requests.post(
        f"{STACK_URL}/api/authenticate",
        json={
            "uin": uin,
            "probeDescriptor": _descriptor(-0.5),
            "liveness": {
                "challengeId": mismatch_challenge,
                "engine": "face-api-128",
                "blinkCount": 1,
                "sweepYaws": _SWEEP_YAWS,
            },
        },
        timeout=30,
    )
    assert mismatch_resp.status_code == 200, mismatch_resp.text
    mismatch_body = mismatch_resp.json()
    assert mismatch_body["status"] == "FAILED"
    assert mismatch_body["verified"] is False
    assert mismatch_body["isFaceMatch"] is False
    assert mismatch_body["compared"] is True
    assert mismatch_body.get("activityToken") is None

    # Unknown UIN returns 404.
    unknown_resp = requests.post(
        f"{STACK_URL}/api/authenticate",
        json={
            "uin": "0000000000",
            "probeDescriptor": _descriptor(0.05),
            "liveness": {
                "challengeId": _challenge("check"),
                "engine": "face-api-128",
                "blinkCount": 1,
                "sweepYaws": _SWEEP_YAWS,
            },
        },
        timeout=15,
    )
    assert unknown_resp.status_code == 404

    # Citizen activity requires the Bearer activityToken and returns enroll + auth events.
    unauth_activity = requests.get(f"{STACK_URL}/api/me/activity", timeout=10)
    assert unauth_activity.status_code == 401

    activity_resp = requests.get(
        f"{STACK_URL}/api/me/activity",
        headers={"Authorization": f"Bearer {activity_token}"},
        timeout=15,
    )
    assert activity_resp.status_code == 200, activity_resp.text
    activity = activity_resp.json()
    assert activity["uin"] == uin
    events = {row.get("event") for row in activity["checks"]}
    assert {"enroll", "authenticate"}.issubset(events)
