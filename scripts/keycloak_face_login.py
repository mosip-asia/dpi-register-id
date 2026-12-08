#!/usr/bin/env python3
"""Install the face-login plug-in on local Keycloak 16.1.1 and bind its flow to register-id.

Same as the Kit guide (docs/kit-keycloak-setup.md): the jar goes into
standalone/deployments, and flow FLOW asks for the UIN, then shows the face
check on the Keycloak page.

Local only. Refuses any Keycloak host that is not localhost. Does not print
the redeem secret.
"""

from __future__ import annotations

import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote, urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]
FLOW = "register id face"
OLD_FLOW = "register id browser"
CLIENT_ID = "register-id"


def _load_env() -> None:
    path = ROOT / ".env"
    if not path.is_file():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        text = line.strip()
        if not text or text.startswith("#") or "=" not in text:
            continue
        key, value = text.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key, value)


def _public_base() -> str:
    base = os.environ.get("KEYCLOAK_PUBLIC_URL", "http://localhost:8080/auth").rstrip("/")
    host = (urlsplit(base).hostname or "").casefold()
    if host not in {"localhost", "127.0.0.1"}:
        raise SystemExit("This script only talks to local Keycloak.")
    return base


def _token(base: str) -> str:
    user = os.environ.get("KEYCLOAK_ADMIN_USER", "")
    password = os.environ.get("KEYCLOAK_ADMIN_PASSWORD", "")
    if not user or not password:
        raise SystemExit("KEYCLOAK_ADMIN_USER and KEYCLOAK_ADMIN_PASSWORD are required.")
    response = requests.post(
        f"{base}/realms/master/protocol/openid-connect/token",
        data={
            "client_id": "admin-cli",
            "username": user,
            "password": password,
            "grant_type": "password",
        },
        timeout=15,
    )
    if response.status_code != 200:
        raise SystemExit(f"Keycloak admin login failed with status {response.status_code}.")
    return str(response.json()["access_token"])


def _request(method: str, url: str, token: str, **kwargs):
    headers = kwargs.pop("headers", {})
    headers["Authorization"] = f"Bearer {token}"
    response = requests.request(method, url, headers=headers, timeout=20, **kwargs)
    if response.status_code >= 400:
        raise SystemExit(f"{method} {url} failed with status {response.status_code}: {response.text[:300]}")
    return response


def _flows(base: str, realm: str, token: str) -> list[dict]:
    return _request("GET", f"{base}/admin/realms/{realm}/authentication/flows", token).json()


def _executions(base: str, realm: str, token: str, alias: str) -> list[dict]:
    return _request(
        "GET",
        f"{base}/admin/realms/{realm}/authentication/flows/{alias}/executions",
        token,
    ).json()


def _ensure_flow(base: str, realm: str, token: str) -> str:
    """Flow FLOW: Username Form (the UIN), then the face check on the Keycloak page. Both REQUIRED.

    An older flow with the same name is replaced. Returns the face execution id.
    """
    _clear_override(base, realm, token)
    for item in _flows(base, realm, token):
        if item.get("alias") in {FLOW, OLD_FLOW}:
            _request("DELETE", f"{base}/admin/realms/{realm}/authentication/flows/{item['id']}", token)
    _request(
        "POST",
        f"{base}/admin/realms/{realm}/authentication/flows",
        token,
        json={
            "alias": FLOW,
            "description": "register-id: UIN (Username Form), then face check.",
            "providerId": "basic-flow",
            "topLevel": True,
            "builtIn": False,
        },
    )
    alias = quote(FLOW, safe="")
    for provider in ("auth-username-form", "register-id-face-login"):
        _request(
            "POST",
            f"{base}/admin/realms/{realm}/authentication/flows/{alias}/executions/execution",
            token,
            json={"provider": provider},
        )
    face = None
    for row in _executions(base, realm, token, alias):
        body = dict(row)
        body["requirement"] = "REQUIRED"
        _request("PUT", f"{base}/admin/realms/{realm}/authentication/flows/{alias}/executions", token, json=body)
        if row.get("providerId") == "register-id-face-login":
            face = row
    if face is None:
        raise SystemExit("Face login was not added. Is the jar deployed? Check the Keycloak log for register-id-face-login.jar.")
    return str(face["id"])


def _configure(base: str, realm: str, token: str, execution_id: str, app_base: str, app_internal: str, secret: str) -> None:
    _request(
        "POST",
        f"{base}/admin/realms/{realm}/authentication/executions/{execution_id}/config",
        token,
        json={
            "alias": "register-id face login",
            "config": {"appBase": app_base, "appInternalBase": app_internal, "redeemSecret": secret},
        },
    )


def _clear_override(base: str, realm: str, token: str) -> None:
    """Keycloak refuses to delete a flow that a client still uses."""
    clients = _request("GET", f"{base}/admin/realms/{realm}/clients", token, params={"clientId": CLIENT_ID}).json()
    for client in clients:
        if client.get("authenticationFlowBindingOverrides"):
            client["authenticationFlowBindingOverrides"] = {}
            _request("PUT", f"{base}/admin/realms/{realm}/clients/{client['id']}", token, json=client)


def _deploy_jar(jar: Path) -> None:
    """Copy the jar into the folder the Kit uses. Keycloak 16 loads the face page only from there."""
    container = os.environ.get("KEYCLOAK_CONTAINER", "register-id-keycloak").strip()
    target = f"{container}:/opt/jboss/keycloak/standalone/deployments/{jar.name}"
    result = subprocess.run(["docker", "cp", str(jar), target], capture_output=True, text=True, check=False)
    if result.returncode != 0:
        raise SystemExit(f"docker cp to {container} failed: {result.stderr.strip()[:200]}")
    old = ROOT / "keycloak" / "providers" / jar.name
    if old.is_file():
        raise SystemExit(f"Remove {old} and restart Keycloak: the same plug-in must not load twice.")
    # The deployment scanner picks the file up within a few seconds.
    for _ in range(30):
        time.sleep(2)
        logs = subprocess.run(
            ["docker", "logs", "--since", "2m", container], capture_output=True, text=True, check=False
        )
        if f'Deployed "{jar.name}"' in (logs.stdout + logs.stderr):
            return
    raise SystemExit("Keycloak did not report the jar as deployed. Check its log.")


def _mapper(base: str, realm: str, token: str, client: dict) -> None:
    mappers = client.get("protocolMappers") or []
    if any(item.get("name") == "uin" for item in mappers):
        return
    _request(
        "POST",
        f"{base}/admin/realms/{realm}/clients/{client['id']}/protocol-mappers/models",
        token,
        json={
            "name": "uin",
            "protocol": "openid-connect",
            "protocolMapper": "oidc-usermodel-attribute-mapper",
            "config": {
                "user.attribute": "uin",
                "claim.name": "uin",
                "jsonType.label": "String",
                "id.token.claim": "true",
                "access.token.claim": "true",
                "userinfo.token.claim": "true",
                "multivalued": "false",
                "aggregate.attrs": "false",
            },
        },
    )


def _bind(base: str, realm: str, token: str, client: dict) -> None:
    flow_id = next(item["id"] for item in _flows(base, realm, token) if item.get("alias") == FLOW)
    overrides = dict(client.get("authenticationFlowBindingOverrides") or {})
    if overrides.get("browser") == flow_id:
        return
    overrides["browser"] = flow_id
    client["authenticationFlowBindingOverrides"] = overrides
    _request("PUT", f"{base}/admin/realms/{realm}/clients/{client['id']}", token, json=client)


def main() -> None:
    _load_env()
    secret = os.environ.get("FACE_LOGIN_REDEEM_SECRET", "").strip()
    if not secret:
        raise SystemExit("FACE_LOGIN_REDEEM_SECRET is empty.")
    jar = ROOT / "keycloak" / "face-login" / "target" / "register-id-face-login.jar"
    if not jar.is_file():
        raise SystemExit("Build keycloak/face-login before running this script.")
    base = _public_base()
    _deploy_jar(jar)
    realm = os.environ.get("KEYCLOAK_REALM", "mosip").strip() or "mosip"
    token = _token(base)
    realm_check = requests.get(f"{base}/realms/{realm}", timeout=10)
    if realm_check.status_code != 200:
        raise SystemExit(f"Realm {realm} is not on this Keycloak.")
    clients = _request(
        "GET",
        f"{base}/admin/realms/{realm}/clients",
        token,
        params={"clientId": CLIENT_ID},
    ).json()
    client = next((item for item in clients if item.get("clientId") == CLIENT_ID), None)
    if client is None:
        raise SystemExit(f"Client {CLIENT_ID} was not found.")
    app_base = os.environ.get("KEYCLOAK_OIDC_REDIRECT_URI", "http://localhost:8000/api/login/callback")
    app_base = app_base.split("/api/login/callback")[0] or "http://localhost:8000"
    execution_id = _ensure_flow(base, realm, token)
    # Keycloak checks the face with the app server to server. In compose, localhost inside the Keycloak
    # container is Keycloak itself, so it calls the app by its service name.
    app_internal = os.environ.get("FACE_LOGIN_APP_INTERNAL_URL", "http://app:8000").strip().rstrip("/")
    _configure(base, realm, token, execution_id, app_base, app_internal, secret)
    _mapper(base, realm, token, client)
    fresh = _request("GET", f"{base}/admin/realms/{realm}/clients/{client['id']}", token).json()
    _bind(base, realm, token, fresh)
    print(f"Face login is bound on local realm {realm}: flow '{FLOW}' (UIN, then face on the Keycloak page).")


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as exc:
        sys.exit(f"Keycloak could not be reached: {exc.__class__.__name__}")
