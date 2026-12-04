#!/usr/bin/env python3
"""Bind the local Keycloak 16.1.1 browser flow (under /auth) to the face-login provider.

Local only. Refuses any Keycloak host that is not localhost. Does not print
the redeem secret. The Sandbox Kit is unchanged until it agrees to load the jar.
"""

from __future__ import annotations

import os
import shutil
import sys
from pathlib import Path
from urllib.parse import urlsplit

import requests

ROOT = Path(__file__).resolve().parents[1]
FLOW = "register id browser"
CREDENTIALS = "register-id credentials"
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


def _ensure_flow(base: str, realm: str, token: str) -> None:
    aliases = {item.get("alias") for item in _flows(base, realm, token)}
    if FLOW in aliases:
        return
    _request(
        "POST",
        f"{base}/admin/realms/{realm}/authentication/flows/browser/copy",
        token,
        json={"newName": FLOW},
    )


def _add_execution(base: str, realm: str, token: str, alias: str, provider: str) -> None:
    _request(
        "POST",
        f"{base}/admin/realms/{realm}/authentication/flows/{alias}/executions/execution",
        token,
        json={"provider": provider},
    )


def _set_requirement(base: str, realm: str, token: str, alias: str, execution: dict, requirement: str) -> None:
    body = dict(execution)
    body["requirement"] = requirement
    _request(
        "PUT",
        f"{base}/admin/realms/{realm}/authentication/flows/{alias}/executions",
        token,
        json=body,
    )


def _raise_until(base: str, realm: str, token: str, execution_id: str, before_id: str, alias: str) -> None:
    for _ in range(12):
        rows = _executions(base, realm, token, alias)
        by_id = {row.get("id"): row for row in rows}
        current = by_id.get(execution_id)
        password = by_id.get(before_id)
        if current is None or password is None:
            return
        if current.get("index", 99) < password.get("index", 0):
            return
        _request(
            "POST",
            f"{base}/admin/realms/{realm}/authentication/executions/{execution_id}/raise-priority",
            token,
        )


def _configure(base: str, realm: str, token: str, execution_id: str, app_base: str, app_internal: str, secret: str) -> None:
    execution = None
    for alias in (CREDENTIALS, FLOW):
        for row in _executions(base, realm, token, alias):
            if row.get("id") == execution_id:
                execution = row
    if execution is None:
        raise SystemExit("Face login execution was not found.")
    payload = {
        "alias": "register-id face login",
        "config": {"appBase": app_base, "appInternalBase": app_internal, "redeemSecret": secret},
    }
    config_id = execution.get("authenticationConfig")
    if config_id:
        _request(
            "PUT",
            f"{base}/admin/realms/{realm}/authentication/config/{config_id}",
            token,
            json=payload,
        )
        return
    _request(
        "POST",
        f"{base}/admin/realms/{realm}/authentication/executions/{execution_id}/config",
        token,
        json=payload,
    )


def _ensure_credentials(base: str, realm: str, token: str) -> str:
    """Face check or password, both alternative. A conditional sibling would make Keycloak drop the password."""
    top = _executions(base, realm, token, FLOW)
    if any(row.get("providerId") == "register-id-face-login" for row in top):
        for row in top:
            if row.get("providerId") == "register-id-face-login":
                return str(row["id"])
    password = next(row for row in top if row.get("providerId") == "auth-username-password-form")
    _request(
        "POST",
        f"{base}/admin/realms/{realm}/authentication/flows/{FLOW}/executions/flow",
        token,
        json={
            "alias": CREDENTIALS,
            "description": "UIN + face login for register-id citizens and staff.",
            "provider": "basic-flow",
            "type": "basic-flow",
        },
    )
    parent = next(
        row
        for row in _executions(base, realm, token, FLOW)
        if row.get("displayName") == CREDENTIALS or row.get("alias") == CREDENTIALS
    )
    _set_requirement(base, realm, token, FLOW, parent, "REQUIRED")
    _raise_until(base, realm, token, str(parent["id"]), str(password["id"]), FLOW)
    _set_requirement(base, realm, token, FLOW, password, "DISABLED")
    _add_execution(base, realm, token, CREDENTIALS, "register-id-face-login")
    _add_execution(base, realm, token, CREDENTIALS, "auth-username-password-form")
    face_login = None
    for row in _executions(base, realm, token, CREDENTIALS):
        if row.get("providerId") in {"register-id-face-login", "auth-username-password-form"}:
            _set_requirement(base, realm, token, CREDENTIALS, row, "ALTERNATIVE")
        if row.get("providerId") == "register-id-face-login":
            face_login = row
    if face_login is None:
        raise SystemExit("Face login execution was not added. Restart Keycloak after the provider jar is in keycloak/providers.")
    return str(face_login["id"])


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
    providers = ROOT / "keycloak" / "providers"
    providers.mkdir(exist_ok=True)
    shutil.copyfile(jar, providers / jar.name)
    base = _public_base()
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
    _ensure_flow(base, realm, token)
    execution_id = _ensure_credentials(base, realm, token)
    # Keycloak redeems the code server to server. In compose, localhost inside the Keycloak
    # container is Keycloak itself, so it calls the app by its service name.
    app_internal = os.environ.get("FACE_LOGIN_APP_INTERNAL_URL", "http://app:8000").strip().rstrip("/")
    _configure(base, realm, token, execution_id, app_base, app_internal, secret)
    _mapper(base, realm, token, client)
    fresh = _request("GET", f"{base}/admin/realms/{realm}/clients/{client['id']}", token).json()
    _bind(base, realm, token, fresh)
    print(f"Face login is bound on local realm {realm}. Restart Keycloak if it was already running before the jar existed.")


if __name__ == "__main__":
    try:
        main()
    except requests.RequestException as exc:
        sys.exit(f"Keycloak could not be reached: {exc.__class__.__name__}")
