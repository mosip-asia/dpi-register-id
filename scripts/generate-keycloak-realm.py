#!/usr/bin/env python3
"""Generate Keycloak 16.1.1 realm import JSON files for a dedicated register-id realm.

Creates realm configuration files ready to import in Keycloak (Admin UI -> Add Realm ->
Select file, or POST /admin/realms):
  - <realm>-realm.json       Standard password login (no face-login JAR required)
  - <realm>-realm-face.json  UIN + register-id-face-login.jar browser flow

Both configurations include:
  - realm roles: `officer`, `admin`
  - public PKCE OIDC client (`pkce.code.challenge.method=S256`) with `uin` claim mapper
  - confidential admin service account (`manage-users`, `view-users` on `realm-management`)
  - initial desk admin user with your chosen username, password, and `admin` role

Keep IDREPO_KEYCLOAK_REALM="mosip" in register-id so backend IDRepo tokens still
authenticate against MOSIP's `mosip` realm.
"""

from __future__ import annotations

import argparse
import copy
import getpass
import json
import os
import secrets
import sys
from pathlib import Path
from typing import Any, Sequence
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_FLOWS_PATH = ROOT / "keycloak" / "realm-base-flows.json"
FACE_FLOW_ALIAS = "register id face"
FACE_SECOND_STEP_ALIAS = "register id face or password"
FACE_CONFIG_ALIAS = "register-id face login"
FACE_AUTHENTICATOR_ID = "register-id-face-login"


def _load_env(env_path: Path | None = None) -> dict[str, str]:
    path = env_path or (ROOT / ".env")
    values: dict[str, str] = {}
    if not path.is_file():
        return values
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values


def _origin(url: str) -> str:
    parsed = urlsplit(url)
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return ""


def _unique(items: Sequence[str]) -> list[str]:
    return list(dict.fromkeys(item for item in items if item))


def _derive_app_base(env_values: dict[str, str]) -> str:
    redirect = env_values.get("KEYCLOAK_OIDC_REDIRECT_URI", "").strip()
    origin = _origin(redirect)
    return origin or "http://localhost:8000"


def _write_secret_json(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(payload, indent=2) + "\n"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
    finally:
        os.chmod(path, 0o600)


def build_realm_config(
    *,
    mode: str,
    realm: str,
    display_name: str,
    app_base: str,
    app_internal_base: str,
    oidc_client_id: str,
    admin_client_id: str,
    admin_client_secret: str,
    admin_username: str,
    admin_password: str,
    redeem_secret: str = "",
    extra_redirect_uris: Sequence[str] = (),
    ssl_required: str = "external",
    admin_email: str | None = None,
    admin_first_name: str = "System",
    admin_last_name: str = "Admin",
    admin_uin: str | None = None,
    temporary_password: bool = False,
    base_flows_path: Path = DEFAULT_BASE_FLOWS_PATH,
) -> dict[str, Any]:
    """Build a Keycloak 16.1.1 realm import dictionary for password or face mode."""
    if mode not in {"password", "face"}:
        raise ValueError(f"Unsupported mode {mode!r}; expected 'password' or 'face'.")
    if not realm.strip():
        raise ValueError("realm must not be empty.")
    if not admin_client_secret.strip():
        raise ValueError("admin_client_secret must not be empty.")
    if not admin_username.strip():
        raise ValueError("admin_username must not be empty.")
    if not admin_password:
        raise ValueError("admin_password must not be empty.")
    if mode == "face" and not redeem_secret.strip():
        raise ValueError("redeem_secret is required when mode is 'face'.")

    base = app_base.strip().rstrip("/")
    internal_base = (app_internal_base or base).strip().rstrip("/")
    redirects = _unique(
        [
            f"{base}/api/login/callback",
            f"{base}/api/desk/login/callback",
            *[uri.strip() for uri in extra_redirect_uris],
        ]
    )
    web_origins = _unique([_origin(uri) for uri in redirects] or [_origin(base)])

    resolved_email = (
        admin_email.strip()
        if admin_email is not None
        else (admin_username.strip() if "@" in admin_username else "")
    )
    resolved_uin = (
        admin_uin.strip()
        if admin_uin is not None
        else (admin_username.strip() if admin_username.strip().isdigit() else "")
    )

    oidc_client: dict[str, Any] = {
        "clientId": oidc_client_id,
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": True,
        "serviceAccountsEnabled": False,
        "standardFlowEnabled": True,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "redirectUris": redirects,
        "webOrigins": web_origins,
        "attributes": {
            "pkce.code.challenge.method": "S256",
        },
        "protocolMappers": [
            {
                "name": "uin",
                "protocol": "openid-connect",
                "protocolMapper": "oidc-usermodel-attribute-mapper",
                "consentRequired": False,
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
            }
        ],
    }

    admin_service_client: dict[str, Any] = {
        "clientId": admin_client_id,
        "enabled": True,
        "protocol": "openid-connect",
        "publicClient": False,
        "serviceAccountsEnabled": True,
        "standardFlowEnabled": False,
        "implicitFlowEnabled": False,
        "directAccessGrantsEnabled": False,
        "clientAuthenticatorType": "client-secret",
        "secret": admin_client_secret,
    }

    admin_user: dict[str, Any] = {
        "username": admin_username.strip(),
        "enabled": True,
        "emailVerified": True,
        "firstName": admin_first_name.strip() or "System",
        "lastName": admin_last_name.strip() or "Admin",
        "credentials": [
            {
                "type": "password",
                "value": admin_password,
                "temporary": temporary_password,
            }
        ],
        "realmRoles": ["admin"],
    }
    if resolved_email:
        admin_user["email"] = resolved_email
    if resolved_uin:
        admin_user["attributes"] = {"uin": [resolved_uin]}

    service_account_user: dict[str, Any] = {
        "username": f"service-account-{admin_client_id}",
        "enabled": True,
        "serviceAccountClientId": admin_client_id,
        "clientRoles": {
            "realm-management": ["manage-users", "view-users"],
        },
    }

    payload: dict[str, Any] = {
        "realm": realm.strip(),
        "displayName": display_name.strip() or realm.strip(),
        "enabled": True,
        "sslRequired": ssl_required,
        "registrationAllowed": False,
        "loginWithEmailAllowed": True,
        "duplicateEmailsAllowed": False,
        "roles": {
            "realm": [
                {
                    "name": "officer",
                    "description": "register-id desk officer role",
                },
                {
                    "name": "admin",
                    "description": "register-id desk administrator role",
                },
            ]
        },
        "clients": [oidc_client, admin_service_client],
        "users": [service_account_user, admin_user],
    }

    if mode == "face":
        base_flows = json.loads(base_flows_path.read_text(encoding="utf-8"))
        flows = copy.deepcopy(base_flows.get("authenticationFlows", []))
        configs = copy.deepcopy(base_flows.get("authenticatorConfig", []))
        flows.extend(
            [
                {
                    "alias": FACE_SECOND_STEP_ALIAS,
                    "description": "Face or password.",
                    "providerId": "basic-flow",
                    "topLevel": False,
                    "builtIn": False,
                    "authenticationExecutions": [
                        {
                            "authenticator": FACE_AUTHENTICATOR_ID,
                            "authenticatorConfig": FACE_CONFIG_ALIAS,
                            "authenticatorFlow": False,
                            "requirement": "ALTERNATIVE",
                            "priority": 10,
                            "userSetupAllowed": False,
                            "autheticatorFlow": False,
                        },
                        {
                            "authenticator": "auth-password-form",
                            "authenticatorFlow": False,
                            "requirement": "ALTERNATIVE",
                            "priority": 20,
                            "userSetupAllowed": False,
                            "autheticatorFlow": False,
                        },
                    ],
                },
                {
                    "alias": FACE_FLOW_ALIAS,
                    "description": "UIN, username or email; then face or password.",
                    "providerId": "basic-flow",
                    "topLevel": True,
                    "builtIn": False,
                    "authenticationExecutions": [
                        {
                            "authenticator": "auth-username-form",
                            "authenticatorFlow": False,
                            "requirement": "REQUIRED",
                            "priority": 10,
                            "userSetupAllowed": False,
                            "autheticatorFlow": False,
                        },
                        {
                            "authenticatorFlow": True,
                            "requirement": "REQUIRED",
                            "priority": 20,
                            "flowAlias": FACE_SECOND_STEP_ALIAS,
                            "userSetupAllowed": False,
                            "autheticatorFlow": True,
                        },
                    ],
                },
            ]
        )
        configs.append(
            {
                "alias": FACE_CONFIG_ALIAS,
                "config": {
                    "appBase": base,
                    "appInternalBase": internal_base,
                    "redeemSecret": redeem_secret,
                },
            }
        )
        payload["browserFlow"] = FACE_FLOW_ALIAS
        payload["registrationFlow"] = "registration"
        payload["directGrantFlow"] = "direct grant"
        payload["resetCredentialsFlow"] = "reset credentials"
        payload["clientAuthenticationFlow"] = "clients"
        payload["dockerAuthenticationFlow"] = "docker auth"
        payload["authenticationFlows"] = flows
        payload["authenticatorConfig"] = configs

    return payload


def _parse_args(argv: Sequence[str] | None, env_values: dict[str, str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Generate Keycloak 16.1.1 realm JSON files (password and/or face login)."
    )
    parser.add_argument(
        "--mode",
        choices=("both", "password", "face"),
        default="both",
        help="Which realm config(s) to generate (default: both).",
    )
    parser.add_argument("--realm", default="register-id", help="Realm name (default: register-id).")
    parser.add_argument(
        "--display-name",
        default="Register ID",
        help="Realm display name (default: Register ID).",
    )
    parser.add_argument(
        "--app-base",
        default=_derive_app_base(env_values),
        help="Public register-id base URL without path (default from .env or http://localhost:8000).",
    )
    parser.add_argument(
        "--app-internal-base",
        default=env_values.get("FACE_LOGIN_APP_INTERNAL_URL", "http://app:8000"),
        help="Internal URL Keycloak uses to redeem face login codes (default from .env or http://app:8000).",
    )
    parser.add_argument(
        "--extra-redirect-uri",
        action="append",
        default=[],
        help="Additional allowed OIDC redirect URI (can be repeated).",
    )
    parser.add_argument(
        "--ssl-required",
        choices=("external", "all", "none"),
        default="external",
        help="Keycloak sslRequired setting (default: external).",
    )
    parser.add_argument(
        "--oidc-client-id",
        default=env_values.get("KEYCLOAK_OIDC_CLIENT_ID", "register-id"),
        help="Public PKCE client ID (default from .env or register-id).",
    )
    parser.add_argument(
        "--admin-client-id",
        default=env_values.get("KEYCLOAK_ADMIN_CLIENT_ID", "register-id-admin"),
        help="Admin service-account client ID (default from .env or register-id-admin).",
    )
    parser.add_argument(
        "--admin-client-secret",
        default=env_values.get("KEYCLOAK_ADMIN_CLIENT_SECRET", ""),
        help="Admin service-account client secret (defaults to KEYCLOAK_ADMIN_CLIENT_SECRET in .env).",
    )
    parser.add_argument(
        "--redeem-secret",
        default=env_values.get("FACE_LOGIN_REDEEM_SECRET", ""),
        help="Face-login redeem secret (defaults to FACE_LOGIN_REDEEM_SECRET in .env).",
    )
    parser.add_argument(
        "--generate-secrets",
        action="store_true",
        help="Generate random secrets when --admin-client-secret or --redeem-secret is empty.",
    )
    parser.add_argument("--admin-username", default="", help="Initial desk admin username.")
    parser.add_argument("--admin-password", default="", help="Initial desk admin password.")
    parser.add_argument("--admin-email", default=None, help="Initial desk admin email (optional).")
    parser.add_argument("--admin-first-name", default="System", help="Initial admin first name.")
    parser.add_argument("--admin-last-name", default="Admin", help="Initial admin last name.")
    parser.add_argument("--admin-uin", default=None, help="Optional UIN attribute for the initial admin.")
    parser.add_argument(
        "--temporary-password",
        action="store_true",
        help="Require password reset on first login for the initial admin user.",
    )
    parser.add_argument(
        "--output-dir",
        default="dist",
        help="Directory to write generated realm JSON files (default: dist).",
    )
    return parser.parse_args(argv)


def _prompt_if_empty(value: str, label: str, *, secret: bool = False) -> str:
    if value:
        return value
    if not sys.stdin.isatty():
        flag = "--admin-password" if secret else "--admin-username"
        raise SystemExit(f"{label} is required in non-interactive mode (pass {flag}).")
    while True:
        entered = getpass.getpass(f"{label}: ") if secret else input(f"{label}: ").strip()
        if secret and entered:
            confirm = getpass.getpass(f"Confirm {label}: ")
            if entered != confirm:
                print("Passwords did not match. Try again.", file=sys.stderr)
                continue
        if entered:
            return entered
        print(f"{label} cannot be empty.", file=sys.stderr)


def main(argv: Sequence[str] | None = None) -> int:
    env_values = _load_env()
    args = _parse_args(argv, env_values)

    admin_username = _prompt_if_empty(args.admin_username.strip(), "Initial admin username")
    admin_password = _prompt_if_empty(args.admin_password, "Initial admin password", secret=True)

    generated_secrets = False
    admin_client_secret = args.admin_client_secret.strip()
    if not admin_client_secret:
        if args.generate_secrets:
            admin_client_secret = secrets.token_urlsafe(32)
            generated_secrets = True
        else:
            raise SystemExit(
                "admin-client-secret is empty. Set KEYCLOAK_ADMIN_CLIENT_SECRET in .env, "
                "pass --admin-client-secret, or pass --generate-secrets."
            )

    modes = ("password", "face") if args.mode == "both" else (args.mode,)
    redeem_secret = args.redeem_secret.strip()
    if "face" in modes and not redeem_secret:
        if args.generate_secrets:
            redeem_secret = secrets.token_urlsafe(32)
            generated_secrets = True
        else:
            raise SystemExit(
                "redeem-secret is required for face mode. Set FACE_LOGIN_REDEEM_SECRET in .env, "
                "pass --redeem-secret, or pass --generate-secrets."
            )

    output_dir = Path(args.output_dir)
    if not output_dir.is_absolute():
        output_dir = ROOT / output_dir

    written: list[Path] = []
    for mode in modes:
        payload = build_realm_config(
            mode=mode,
            realm=args.realm,
            display_name=args.display_name,
            app_base=args.app_base,
            app_internal_base=args.app_internal_base,
            oidc_client_id=args.oidc_client_id,
            admin_client_id=args.admin_client_id,
            admin_client_secret=admin_client_secret,
            admin_username=admin_username,
            admin_password=admin_password,
            redeem_secret=redeem_secret,
            extra_redirect_uris=args.extra_redirect_uri,
            ssl_required=args.ssl_required,
            admin_email=args.admin_email,
            admin_first_name=args.admin_first_name,
            admin_last_name=args.admin_last_name,
            admin_uin=args.admin_uin,
            temporary_password=args.temporary_password,
        )
        filename = f"{args.realm.strip()}-realm{'-face' if mode == 'face' else ''}.json"
        target = output_dir / filename
        _write_secret_json(target, payload)
        written.append(target)

    print(f"Generated Keycloak realm config(s) for realm '{args.realm}' (admin user: '{admin_username}'):")
    for path in written:
        print(f"  - {path}")
    if generated_secrets:
        print("Generated random client/redeem secrets inside the output file(s) (mode 0600).")
    print("Keep IDREPO_KEYCLOAK_REALM=mosip in register-id when using a separate application realm.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
