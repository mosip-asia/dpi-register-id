import importlib.util
import json
import stat
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT_PATH = ROOT / "scripts" / "generate-keycloak-realm.py"


def _load_generator():
    spec = importlib.util.spec_from_file_location("generate_keycloak_realm", SCRIPT_PATH)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_build_password_realm_config():
    gen = _load_generator()
    cfg = gen.build_realm_config(
        mode="password",
        realm="register-id",
        display_name="Register ID",
        app_base="https://register.sandbox.example.net",
        app_internal_base="http://register-id:8000",
        oidc_client_id="register-id",
        admin_client_id="register-id-admin",
        admin_client_secret="admin-client-sec",
        admin_username="desk-admin@example.com",
        admin_password="StrongPassword!1",
        extra_redirect_uris=["http://register.localhost/api/login/callback"],
    )

    assert cfg["realm"] == "register-id"
    assert cfg["enabled"] is True
    assert "authenticationFlows" not in cfg

    role_names = [r["name"] for r in cfg["roles"]["realm"]]
    assert role_names == ["officer", "admin"]

    clients = {c["clientId"]: c for c in cfg["clients"]}
    oidc = clients["register-id"]
    assert oidc["publicClient"] is True
    assert oidc["attributes"]["pkce.code.challenge.method"] == "S256"
    assert "https://register.sandbox.example.net/api/login/callback" in oidc["redirectUris"]
    assert "https://register.sandbox.example.net/api/desk/login/callback" in oidc["redirectUris"]
    assert "http://register.localhost/api/login/callback" in oidc["redirectUris"]
    assert "https://register.sandbox.example.net" in oidc["webOrigins"]
    assert [m["name"] for m in oidc["protocolMappers"]] == ["uin"]
    assert "authenticationFlowBindingOverrides" not in oidc

    admin_client = clients["register-id-admin"]
    assert admin_client["publicClient"] is False
    assert admin_client["serviceAccountsEnabled"] is True
    assert admin_client["secret"] == "admin-client-sec"

    users = {u["username"]: u for u in cfg["users"]}
    sa = users["service-account-register-id-admin"]
    assert sa["serviceAccountClientId"] == "register-id-admin"
    assert sa["clientRoles"]["realm-management"] == ["manage-users", "view-users"]

    admin_user = users["desk-admin@example.com"]
    assert admin_user["email"] == "desk-admin@example.com"
    assert admin_user["credentials"] == [
        {"type": "password", "value": "StrongPassword!1", "temporary": False}
    ]
    assert admin_user["realmRoles"] == ["admin"]


def test_build_face_realm_config():
    gen = _load_generator()
    cfg = gen.build_realm_config(
        mode="face",
        realm="register-id",
        display_name="Register ID",
        app_base="https://register.sandbox.example.net",
        app_internal_base="http://register-id:8000",
        oidc_client_id="register-id",
        admin_client_id="register-id-admin",
        admin_client_secret="admin-client-sec",
        admin_username="1234567890",
        admin_password="StrongPassword!1",
        redeem_secret="redeem-secret-xyz",
        temporary_password=True,
    )

    assert cfg["browserFlow"] == "register id face"
    assert cfg["clientAuthenticationFlow"] == "clients"

    flow_aliases = [f["alias"] for f in cfg["authenticationFlows"]]
    assert "browser" in flow_aliases
    assert "clients" in flow_aliases
    assert "register id face" in flow_aliases
    assert "register id face or password" in flow_aliases

    clients = {c["clientId"]: c for c in cfg["clients"]}
    assert "authenticationFlowBindingOverrides" not in clients["register-id"]

    face_flow = next(f for f in cfg["authenticationFlows"] if f["alias"] == "register id face")
    assert face_flow["topLevel"] is True
    assert face_flow["authenticationExecutions"] == [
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
            "flowAlias": "register id face or password",
            "userSetupAllowed": False,
            "autheticatorFlow": True,
        },
    ]

    second_step = next(
        f for f in cfg["authenticationFlows"] if f["alias"] == "register id face or password"
    )
    assert second_step["topLevel"] is False
    assert second_step["authenticationExecutions"] == [
        {
            "authenticator": "register-id-face-login",
            "authenticatorConfig": "register-id face login",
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
    ]

    configs = {c["alias"]: c["config"] for c in cfg["authenticatorConfig"]}
    assert configs["register-id face login"] == {
        "appBase": "https://register.sandbox.example.net",
        "appInternalBase": "http://register-id:8000",
        "redeemSecret": "redeem-secret-xyz",
    }

    users = {u["username"]: u for u in cfg["users"]}
    admin_user = users["1234567890"]
    assert admin_user["attributes"] == {"uin": ["1234567890"]}
    assert admin_user["credentials"][0]["temporary"] is True


def test_face_mode_requires_redeem_secret():
    gen = _load_generator()
    with pytest.raises(ValueError, match="redeem_secret"):
        gen.build_realm_config(
            mode="face",
            realm="register-id",
            display_name="Register ID",
            app_base="http://localhost:8000",
            app_internal_base="http://app:8000",
            oidc_client_id="register-id",
            admin_client_id="register-id-admin",
            admin_client_secret="sec",
            admin_username="admin@example.com",
            admin_password="pw",
            redeem_secret="",
        )


def test_cli_writes_both_files_with_0600_mode(tmp_path: Path, capsys):
    gen = _load_generator()
    rc = gen.main(
        [
            "--mode",
            "both",
            "--realm",
            "custom-id",
            "--app-base",
            "http://localhost:8000",
            "--admin-username",
            "ops@example.com",
            "--admin-password",
            "SecretPass!1",
            "--admin-client-secret",
            "client-secret-123",
            "--redeem-secret",
            "redeem-secret-123",
            "--output-dir",
            str(tmp_path),
        ]
    )
    assert rc == 0
    captured = capsys.readouterr()
    assert "SecretPass!1" not in captured.out
    assert "client-secret-123" not in captured.out
    assert "redeem-secret-123" not in captured.out

    pw_file = tmp_path / "custom-id-realm.json"
    face_file = tmp_path / "custom-id-realm-face.json"
    assert pw_file.is_file()
    assert face_file.is_file()
    assert stat.S_IMODE(pw_file.stat().st_mode) == 0o600
    assert stat.S_IMODE(face_file.stat().st_mode) == 0o600

    pw_data = json.loads(pw_file.read_text(encoding="utf-8"))
    face_data = json.loads(face_file.read_text(encoding="utf-8"))
    assert "authenticationFlows" not in pw_data
    assert any(f["alias"] == "register id face" for f in face_data["authenticationFlows"])
