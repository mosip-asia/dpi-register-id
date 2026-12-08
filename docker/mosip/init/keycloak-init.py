#!/usr/bin/env python3
"""Idempotent Keycloak initialization for real MOSIP 1.2.0.1 + register-id."""

from __future__ import annotations

import base64
import json
import os
import sys
import time
from pathlib import Path
from urllib.parse import urlsplit

import requests


def _env(name: str) -> str:
    val = os.environ.get(name, "").strip()
    if not val:
        raise SystemExit(f"Missing required environment variable: {name}")
    return val


def _admin_token(base: str, user: str, password: str) -> str:
    r = requests.post(
        f"{base}/realms/master/protocol/openid-connect/token",
        data={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": user,
            "password": password,
        },
        timeout=15,
    )
    if r.status_code != 200:
        raise SystemExit(f"Keycloak admin login failed: HTTP {r.status_code} {r.text[:200]}")
    return str(r.json()["access_token"])


def _ensure_realm(base: str, realm: str, headers: dict[str, str]) -> None:
    r = requests.get(f"{base}/admin/realms/{realm}", headers=headers, timeout=10)
    if r.status_code == 200:
        print(f"realm {realm}: exists")
        return
    if r.status_code != 404:
        raise SystemExit(f"realm lookup failed: HTTP {r.status_code} {r.text[:200]}")
    created = requests.post(
        f"{base}/admin/realms",
        headers=headers,
        json={"realm": realm, "enabled": True},
        timeout=15,
    )
    if created.status_code not in (201, 204):
        raise SystemExit(f"realm create failed: HTTP {created.status_code} {created.text[:200]}")
    print(f"realm {realm}: created")


def _ensure_realm_role(realm_url: str, headers: dict[str, str], name: str) -> dict:
    r = requests.get(f"{realm_url}/roles/{name}", headers=headers, timeout=10)
    if r.status_code == 404:
        cr = requests.post(f"{realm_url}/roles", headers=headers, json={"name": name}, timeout=10)
        if cr.status_code not in (201, 204, 409):
            raise SystemExit(f"create role {name} failed: HTTP {cr.status_code} {cr.text[:200]}")
        r = requests.get(f"{realm_url}/roles/{name}", headers=headers, timeout=10)
    if r.status_code != 200:
        raise SystemExit(f"get role {name} failed: HTTP {r.status_code} {r.text[:200]}")
    return r.json()


def _find_client(realm_url: str, headers: dict[str, str], client_id: str) -> dict | None:
    r = requests.get(f"{realm_url}/clients", params={"clientId": client_id}, headers=headers, timeout=10)
    if r.status_code != 200:
        raise SystemExit(f"lookup client {client_id} failed: HTTP {r.status_code}")
    items = r.json()
    return items[0] if items else None


def _ensure_service_client(
    realm_url: str,
    headers: dict[str, str],
    client_id: str,
    secret: str,
    lifespan_seconds: str | None = "86400",
) -> dict:
    client = _find_client(realm_url, headers, client_id)
    payload = {
        "clientId": client_id,
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": False,
        "serviceAccountsEnabled": True,
        "standardFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "clientAuthenticatorType": "client-secret",
        "secret": secret,
    }
    if client is None:
        r = requests.post(f"{realm_url}/clients", headers=headers, json=payload, timeout=10)
        if r.status_code not in (201, 204):
            raise SystemExit(f"create client {client_id} failed: HTTP {r.status_code} {r.text[:200]}")
        print(f"client {client_id}: created")
        client = _find_client(realm_url, headers, client_id)
        assert client is not None
    else:
        updated = {**client, **payload}
        r = requests.put(f"{realm_url}/clients/{client['id']}", headers=headers, json=updated, timeout=10)
        if r.status_code not in (200, 204):
            raise SystemExit(f"update client {client_id} failed: HTTP {r.status_code} {r.text[:200]}")
        print(f"client {client_id}: updated")

    if lifespan_seconds:
        client = _find_client(realm_url, headers, client_id)
        assert client is not None
        attrs = dict(client.get("attributes") or {})
        if attrs.get("access.token.lifespan") != lifespan_seconds:
            attrs["access.token.lifespan"] = lifespan_seconds
            client["attributes"] = attrs
            r = requests.put(f"{realm_url}/clients/{client['id']}", headers=headers, json=client, timeout=10)
            if r.status_code not in (200, 204):
                raise SystemExit(f"update lifespan {client_id} failed: HTTP {r.status_code}")
    return _find_client(realm_url, headers, client_id)  # type: ignore[return-value]


def _ensure_audience_mapper(realm_url: str, headers: dict[str, str], client: dict) -> None:
    url = f"{realm_url}/clients/{client['id']}/protocol-mappers/models"
    name = f"{client['clientId']}-audience"
    existing = requests.get(url, headers=headers, timeout=10).json()
    if any(m.get("name") == name for m in existing):
        return
    r = requests.post(
        url,
        headers=headers,
        json={
            "name": name,
            "protocol": "openid-connect",
            "protocolMapper": "oidc-audience-mapper",
            "config": {
                "included.client.audience": client["clientId"],
                "id.token.claim": "false",
                "access.token.claim": "true",
            },
        },
        timeout=10,
    )
    if r.status_code not in (201, 204):
        raise SystemExit(f"audience mapper on {client['clientId']} failed: HTTP {r.status_code} {r.text[:200]}")
    print(f"client {client['clientId']}: added audience mapper")


def _ensure_realm_roles_on_sa(realm_url: str, headers: dict[str, str], client: dict, role_names: list[str]) -> None:
    sa = requests.get(
        f"{realm_url}/clients/{client['id']}/service-account-user", headers=headers, timeout=10
    ).json()
    roles = [_ensure_realm_role(realm_url, headers, name) for name in role_names]
    r = requests.post(
        f"{realm_url}/users/{sa['id']}/role-mappings/realm",
        headers=headers,
        json=roles,
        timeout=10,
    )
    if r.status_code not in (200, 204):
        raise SystemExit(f"assign realm roles to {client['clientId']} failed: HTTP {r.status_code}")


def _ensure_admin_sa_roles(realm_url: str, headers: dict[str, str], client: dict) -> None:
    sa = requests.get(
        f"{realm_url}/clients/{client['id']}/service-account-user", headers=headers, timeout=10
    ).json()
    rm = _find_client(realm_url, headers, "realm-management")
    if rm is None:
        raise SystemExit("realm-management client not found")
    available = requests.get(f"{realm_url}/clients/{rm['id']}/roles", headers=headers, timeout=10).json()
    wanted = [role for role in available if role.get("name") in {"manage-users", "view-users"}]
    r = requests.post(
        f"{realm_url}/users/{sa['id']}/role-mappings/clients/{rm['id']}",
        headers=headers,
        json=wanted,
        timeout=10,
    )
    if r.status_code not in (200, 204):
        raise SystemExit(f"assign realm-management roles failed: HTTP {r.status_code} {r.text[:200]}")


def _ensure_public_pkce_client(
    realm_url: str,
    headers: dict[str, str],
    client_id: str,
    redirect_uris: list[str],
    web_origins: list[str],
) -> None:
    client = _find_client(realm_url, headers, client_id)
    attrs = dict((client or {}).get("attributes") or {})
    attrs["pkce.code.challenge.method"] = "S256"
    payload = {
        "clientId": client_id,
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": True,
        "serviceAccountsEnabled": False,
        "standardFlowEnabled": True,
        "directAccessGrantsEnabled": False,
        "redirectUris": redirect_uris,
        "webOrigins": web_origins,
        "attributes": attrs,
    }
    if client is None:
        r = requests.post(f"{realm_url}/clients", headers=headers, json=payload, timeout=10)
        if r.status_code not in (201, 204):
            raise SystemExit(f"create public client {client_id} failed: HTTP {r.status_code} {r.text[:200]}")
        client = _find_client(realm_url, headers, client_id)
        assert client is not None
        print(f"client {client_id}: created")
    else:
        existing_uris = list(client.get("redirectUris") or [])
        merged_uris = list(dict.fromkeys([*existing_uris, *redirect_uris]))
        existing_origins = list(client.get("webOrigins") or [])
        merged_origins = list(dict.fromkeys([*existing_origins, *web_origins]))
        updated = {
            **client,
            **payload,
            "redirectUris": merged_uris,
            "webOrigins": merged_origins,
        }
        r = requests.put(f"{realm_url}/clients/{client['id']}", headers=headers, json=updated, timeout=10)
        if r.status_code not in (200, 204):
            raise SystemExit(f"update public client {client_id} failed: HTTP {r.status_code} {r.text[:200]}")
        print(f"client {client_id}: updated")

    mappers_url = f"{realm_url}/clients/{client['id']}/protocol-mappers/models"
    mappers = requests.get(mappers_url, headers=headers, timeout=10).json()
    if not any(m.get("name") == "uin" for m in mappers):
        r = requests.post(
            mappers_url,
            headers=headers,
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
                },
            },
            timeout=10,
        )
        if r.status_code not in (201, 204):
            raise SystemExit(f"add uin mapper failed: HTTP {r.status_code} {r.text[:200]}")
        print(f"client {client_id}: added uin mapper")


def _verify_token(base: str, realm: str, client_id: str, secret: str) -> None:
    r = requests.post(
        f"{base}/realms/{realm}/protocol/openid-connect/token",
        data={
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": secret,
        },
        timeout=10,
    )
    if r.status_code != 200:
        raise SystemExit(f"token test failed for {client_id}: HTTP {r.status_code}")
    part = r.json()["access_token"].split(".")[1]
    part += "=" * (-len(part) % 4)
    claims = json.loads(base64.urlsafe_b64decode(part))
    print(f"  verified {client_id}: aud={claims.get('aud')} roles={claims.get('realm_access', {}).get('roles')}")


def _wait_for_authenticator(
    base: str, headers: dict[str, str], provider_id: str, timeout_seconds: int = 30
) -> None:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        r = requests.get(f"{base}/admin/serverinfo", headers=headers, timeout=10)
        if r.status_code == 200:
            provs = (
                ((r.json().get("providers") or {}).get("authenticator") or {}).get("providers")
                or {}
            )
            if provider_id in provs:
                return
        time.sleep(2)
    raise SystemExit(
        f"Authenticator '{provider_id}' was not registered on Keycloak within {timeout_seconds}s. "
        "Ensure dist/register-id-face-login.jar is built and deployed."
    )


def _import_realm_file(base: str, headers: dict[str, str], import_file: str) -> None:
    path = Path("/opt/mosip/dist") / import_file
    if not path.is_file():
        raise SystemExit(f"KEYCLOAK_REALM_IMPORT_FILE not found: {path}")
    raw_text = path.read_text(encoding="utf-8")
    payload = json.loads(raw_text)
    target_realm = str(payload.get("realm") or "").strip()
    if not target_realm:
        raise SystemExit(f"Realm import file {path} has empty 'realm' field.")
    check = requests.get(f"{base}/admin/realms/{target_realm}", headers=headers, timeout=10)
    if check.status_code == 200:
        print(f"realm {target_realm}: already exists (skipping import)")
        return
    if check.status_code != 404:
        raise SystemExit(
            f"check realm {target_realm} failed: HTTP {check.status_code} {check.text[:200]}"
        )
    if "register-id-face-login" in raw_text:
        _wait_for_authenticator(base, headers, "register-id-face-login", 30)
    res = requests.post(f"{base}/admin/realms", headers=headers, json=payload, timeout=20)
    if res.status_code != 201:
        raise SystemExit(
            f"import realm {target_realm} from {import_file} failed: HTTP {res.status_code} {res.text[:200]}"
        )
    print(f"realm {target_realm}: imported from {import_file}")


def main() -> None:
    base = _env("KEYCLOAK_INTERNAL_URL").rstrip("/")
    realm = _env("KEYCLOAK_REALM")
    idrepo_realm = os.environ.get("IDREPO_KEYCLOAK_REALM", "").strip() or realm
    import_file = os.environ.get("KEYCLOAK_REALM_IMPORT_FILE", "").strip()
    admin_user = _env("KEYCLOAK_ADMIN_USER")
    admin_pw = _env("KEYCLOAK_ADMIN_PASSWORD")
    idrepo_client_id = _env("IDREPO_CLIENT_ID")
    idrepo_client_secret = _env("IDREPO_CLIENT_SECRET")
    mosip_auth_secret = _env("IDREPO_AUTH_SECRET")
    admin_client_id = _env("KEYCLOAK_ADMIN_CLIENT_ID")
    admin_client_secret = _env("KEYCLOAK_ADMIN_CLIENT_SECRET")
    oidc_client_id = _env("KEYCLOAK_OIDC_CLIENT_ID")
    oidc_redirect = _env("KEYCLOAK_OIDC_REDIRECT_URI")
    desk_redirect = os.environ.get("KEYCLOAK_DESK_REDIRECT_URI", "").strip()

    token = _admin_token(base, admin_user, admin_pw)
    headers = {"Authorization": f"Bearer {token}"}

    _ensure_realm(base, idrepo_realm, headers)
    idrepo_realm_url = f"{base}/admin/realms/{idrepo_realm}"
    for role_name in ("ID_REPOSITORY", "REGISTRATION_PROCESSOR", "GLOBAL_ADMIN"):
        _ensure_realm_role(idrepo_realm_url, headers, role_name)

    idrepo_sa = _ensure_service_client(idrepo_realm_url, headers, idrepo_client_id, idrepo_client_secret)
    _ensure_audience_mapper(idrepo_realm_url, headers, idrepo_sa)
    _ensure_realm_roles_on_sa(idrepo_realm_url, headers, idrepo_sa, ["ID_REPOSITORY", "REGISTRATION_PROCESSOR"])

    mosip_sa = _ensure_service_client(idrepo_realm_url, headers, "mosip-idrepo-client", mosip_auth_secret)
    _ensure_audience_mapper(idrepo_realm_url, headers, mosip_sa)
    _ensure_realm_roles_on_sa(idrepo_realm_url, headers, mosip_sa, ["ID_REPOSITORY", "REGISTRATION_PROCESSOR"])

    if import_file:
        _import_realm_file(base, headers, import_file)
    else:
        _ensure_realm(base, realm, headers)
        realm_url = f"{base}/admin/realms/{realm}"
        for role_name in ("officer", "admin"):
            _ensure_realm_role(realm_url, headers, role_name)

        admin_sa = _ensure_service_client(
            realm_url, headers, admin_client_id, admin_client_secret, lifespan_seconds=None
        )
        _ensure_admin_sa_roles(realm_url, headers, admin_sa)

        parsed = urlsplit(oidc_redirect)
        origin = f"{parsed.scheme}://{parsed.netloc}" if parsed.scheme and parsed.netloc else ""
        redirects = list(
            dict.fromkeys(
                u
                for u in (
                    oidc_redirect,
                    desk_redirect,
                    "http://register.localhost/api/login/callback",
                    "http://register.localhost/api/desk/login/callback",
                )
                if u
            )
        )
        origins = list(dict.fromkeys(u for u in (origin, "http://register.localhost") if u))
        _ensure_public_pkce_client(realm_url, headers, oidc_client_id, redirects, origins)

    _verify_token(base, idrepo_realm, idrepo_client_id, idrepo_client_secret)
    _verify_token(base, idrepo_realm, "mosip-idrepo-client", mosip_auth_secret)


if __name__ == "__main__":
    sys.exit(main())
