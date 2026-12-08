"""Keycloak provisioning client tests. HTTP is mocked; no live server is used."""

import importlib
import inspect
import logging
from typing import Any

import pytest
import requests

import register_id.keycloak as keycloak

CITIZEN_PASSWORD = "citizen-only-secret"
ADMIN_PASSWORD = "admin-only-secret"
ADMIN_TOKEN = "admin-token-do-not-log"
UIN = "1234567890"
EMAIL = "ada@example.com"
FULL_NAME = "Ada Lovelace"


class FakeResponse:
    def __init__(
        self,
        status_code: int,
        payload: Any = None,
        text: str = "",
        json_error: bool = False,
    ):
        self.status_code = status_code
        self._payload = payload
        self.text = text
        self._json_error = json_error

    def json(self) -> Any:
        if self._json_error:
            raise ValueError("not json")
        if self._payload is None:
            return {}
        return self._payload


def make_client(**overrides: str) -> keycloak.KeycloakBridgeClient:
    settings = {
        "base_url": "http://keycloak.test/auth",
        "admin_user": "kc-admin",
        "admin_pass": ADMIN_PASSWORD,
        "realm": "mosip",
        "client_id": "register-id",
        "client_secret": "service-secret",
    }
    settings.update(overrides)
    return keycloak.KeycloakBridgeClient(**settings)


def user_record(
    uin_attribute: Any = None,
    *,
    include_attributes: bool = True,
    user_id: str = "user-1",
    username: str = UIN,
) -> dict[str, Any]:
    record: dict[str, Any] = {"id": user_id, "username": username}
    if include_attributes:
        attributes: dict[str, Any] = {}
        if uin_attribute is not None:
            attributes["uin"] = uin_attribute
        record["attributes"] = attributes
    return record


def install_create(monkeypatch: pytest.MonkeyPatch, status: int, exc: Exception | None = None):
    def post(url: str, data: dict | None = None, json: dict | None = None, headers=None, timeout=None):
        if url.endswith("/protocol/openid-connect/token"):
            echoed = f"{ADMIN_PASSWORD} {ADMIN_TOKEN} {CITIZEN_PASSWORD}"
            return FakeResponse(200, {"access_token": ADMIN_TOKEN}, text=echoed)
        if url.endswith("/users"):
            if exc is not None:
                raise exc
            return FakeResponse(status, text=f"create failed {CITIZEN_PASSWORD} {ADMIN_TOKEN}")
        raise AssertionError(f"unexpected POST {url}")

    monkeypatch.setattr(keycloak.requests, "post", post)
    return post


def test_provision_result_is_boolean_compatible():
    created = keycloak.ProvisionResult(True, True, "created")
    failed = keycloak.ProvisionResult(False, False, "admin token unavailable")

    assert bool(created) is True
    assert bool(failed) is False
    assert created.ok is True and created.created is True and created.detail == "created"
    assert failed.ok is False and failed.created is False
    assert int(created) == 1 and int(failed) == 0


def test_create_sends_password_only_as_credential_and_omits_biometrics(monkeypatch):
    calls: list[tuple[str, dict]] = []

    def post(url: str, data=None, json=None, headers=None, timeout=None):
        calls.append((url, {"data": data, "json": json, "headers": headers}))
        if url.endswith("/protocol/openid-connect/token"):
            return FakeResponse(200, {"access_token": ADMIN_TOKEN})
        return FakeResponse(201)

    monkeypatch.setattr(keycloak.requests, "post", post)
    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)

    assert result.ok is True
    assert result.created is True
    assert result.detail == "created"
    assert bool(result) is True

    token_call = calls[0][1]
    assert token_call["data"]["grant_type"] == "client_credentials"
    assert token_call["data"]["client_secret"] == "service-secret"
    assert "password" not in token_call["data"]
    assert CITIZEN_PASSWORD not in str(token_call["data"])

    create_call = calls[1][1]
    payload = create_call["json"]
    assert payload["username"] == UIN
    assert payload["firstName"] == "Ada"
    assert payload["lastName"] == "Lovelace"
    assert payload["attributes"] == {"uin": [UIN]}
    assert "individualBiometrics" not in payload["attributes"]
    assert "individualBiometrics" not in str(payload)
    assert payload["credentials"] == [
        {"type": "password", "value": CITIZEN_PASSWORD, "temporary": False}
    ]
    assert create_call["headers"]["Authorization"] == f"Bearer {ADMIN_TOKEN}"
    leaked = [
        key
        for key, value in _scalar_items(payload)
        if value == CITIZEN_PASSWORD and key != "value"
    ]
    assert leaked == []


@pytest.mark.parametrize("status", [200, 204, 400, 401, 403, 500])
def test_non_201_and_non_409_create_status_fails(monkeypatch, status):
    install_create(monkeypatch, status)
    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False
    assert result.created is False
    assert result.detail == f"keycloak status {status}"
    assert bool(result) is False


def test_network_error_on_create_fails(monkeypatch):
    install_create(monkeypatch, 201, exc=requests.ConnectionError("down"))
    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False
    assert result.created is False
    assert result.detail == "network error"


def test_missing_client_secret_does_not_call_keycloak(monkeypatch):
    def post(*args, **kwargs):
        raise AssertionError("token request must not run without a client secret")

    monkeypatch.setattr(keycloak.requests, "post", post)
    result = make_client(client_id="", client_secret="").provision_citizen(
        UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD
    )
    assert result.ok is False
    assert result.created is False
    assert result.detail == "admin token unavailable"
    assert bool(result) is False


def test_admin_password_default_is_not_hardcoded(monkeypatch):
    monkeypatch.setenv("KEYCLOAK_ADMIN_USER", "admin")
    monkeypatch.setenv("KEYCLOAK_ADMIN_PASSWORD", "admin")
    reloaded = importlib.reload(keycloak)
    assert not hasattr(reloaded, "KEYCLOAK_ADMIN_USER")
    assert not hasattr(reloaded, "KEYCLOAK_ADMIN_PASSWORD")
    parameters = inspect.signature(reloaded.KeycloakBridgeClient.__init__).parameters
    assert parameters["admin_user"].default == ""
    assert parameters["admin_pass"].default == ""


@pytest.mark.parametrize(
    ("token_response", "detail"),
    [
        (FakeResponse(401, {"error": "invalid_grant"}, text=ADMIN_PASSWORD), "admin token unavailable"),
        (FakeResponse(200, {"token_type": "Bearer"}), "admin token unavailable"),
        (FakeResponse(200, json_error=True), "admin token unavailable"),
    ],
)
def test_missing_admin_token_fails(monkeypatch, token_response, detail):
    def post(url, data=None, json=None, headers=None, timeout=None):
        assert url.endswith("/protocol/openid-connect/token")
        return token_response

    monkeypatch.setattr(keycloak.requests, "post", post)
    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False
    assert result.detail == detail


def test_token_network_error_fails(monkeypatch):
    def post(url, data=None, json=None, headers=None, timeout=None):
        raise requests.Timeout("timed out")

    monkeypatch.setattr(keycloak.requests, "post", post)
    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False
    assert result.detail == "admin token unavailable"


def test_409_same_uin_resets_password_and_is_not_created(monkeypatch):
    calls: list[str] = []

    def post(url, data=None, json=None, headers=None, timeout=None):
        calls.append(f"POST {url}")
        if url.endswith("/protocol/openid-connect/token"):
            assert data["grant_type"] == "client_credentials"
            assert "password" not in data
            assert CITIZEN_PASSWORD not in str(data)
            return FakeResponse(200, {"access_token": ADMIN_TOKEN})
        assert json["credentials"][0]["value"] == CITIZEN_PASSWORD
        return FakeResponse(409, text="User exists with same username")

    def get(*args, **kwargs):
        raise AssertionError("409 must not look up a user to reset a password")

    def put(*args, **kwargs):
        raise AssertionError("409 must not call reset-password")

    monkeypatch.setattr(keycloak.requests, "post", post)
    monkeypatch.setattr(keycloak.requests, "get", get)
    monkeypatch.setattr(keycloak.requests, "put", put)

    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False
    assert result.created is False
    assert result.detail == "account already exists"
    assert "password" not in result.detail
    assert bool(result) is False
    assert calls == [
        "POST http://keycloak.test/auth/realms/mosip/protocol/openid-connect/token",
        "POST http://keycloak.test/auth/admin/realms/mosip/users",
    ]
    assert not any("reset-password" in call for call in calls)


@pytest.mark.parametrize(
    "record",
    [
        user_record(["9999999999"]),
        user_record([UIN, "9999999999"]),
        user_record(None),
        user_record([]),
        user_record([""]),
        user_record(include_attributes=False),
    ],
)
def test_409_without_matching_uin_is_not_success(monkeypatch, record):
    put_called = False

    def post(url, data=None, json=None, headers=None, timeout=None):
        if url.endswith("/protocol/openid-connect/token"):
            return FakeResponse(200, {"access_token": ADMIN_TOKEN})
        return FakeResponse(409)

    def get(url, params=None, headers=None, timeout=None):
        return FakeResponse(200, [record])

    def put(*args, **kwargs):
        nonlocal put_called
        put_called = True
        raise AssertionError("password must not be reset when the UIN does not match")

    monkeypatch.setattr(keycloak.requests, "post", post)
    monkeypatch.setattr(keycloak.requests, "get", get)
    monkeypatch.setattr(keycloak.requests, "put", put)

    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False
    assert result.created is False
    assert result.detail == "account already exists"
    assert put_called is False


def test_409_string_uin_attribute_matches(monkeypatch):
    def post(url, data=None, json=None, headers=None, timeout=None):
        if url.endswith("/protocol/openid-connect/token"):
            return FakeResponse(200, {"access_token": ADMIN_TOKEN})
        return FakeResponse(409)

    def get(url, params=None, headers=None, timeout=None):
        return FakeResponse(200, [user_record(f"  {UIN}  ")])

    def put(url, json=None, headers=None, timeout=None):
        raise AssertionError("409 must not call reset-password")

    monkeypatch.setattr(keycloak.requests, "post", post)
    monkeypatch.setattr(keycloak.requests, "get", get)
    monkeypatch.setattr(keycloak.requests, "put", put)

    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False
    assert result.created is False
    assert result.detail == "account already exists"


def test_409_lookup_or_reset_failure_is_not_success(monkeypatch):
    cases = [
        ("lookup-status", FakeResponse(500, text=CITIZEN_PASSWORD), None, "account already exists"),
        ("lookup-empty", FakeResponse(200, []), None, "account already exists"),
        ("lookup-error", requests.ConnectionError("down"), None, "account already exists"),
        ("reset-status", FakeResponse(200, [user_record([UIN])]), FakeResponse(400, text=CITIZEN_PASSWORD), "account already exists"),
        ("reset-error", FakeResponse(200, [user_record([UIN])]), requests.Timeout("slow"), "account already exists"),
    ]

    for name, lookup, reset, detail in cases:
        def post(url, data=None, json=None, headers=None, timeout=None):
            if url.endswith("/protocol/openid-connect/token"):
                return FakeResponse(200, {"access_token": ADMIN_TOKEN})
            return FakeResponse(409)

        def get(url, params=None, headers=None, timeout=None):
            if isinstance(lookup, Exception):
                raise lookup
            return lookup

        def put(url, json=None, headers=None, timeout=None):
            if isinstance(reset, Exception):
                raise reset
            return reset

        monkeypatch.setattr(keycloak.requests, "post", post)
        monkeypatch.setattr(keycloak.requests, "get", get)
        monkeypatch.setattr(keycloak.requests, "put", put)
        result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
        assert result.ok is False, name
        assert result.created is False, name
        assert result.detail == detail, name


def test_secrets_are_not_logged(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger="register_id.keycloak")

    def post(url, data=None, json=None, headers=None, timeout=None):
        if url.endswith("/protocol/openid-connect/token"):
            return FakeResponse(200, {"access_token": ADMIN_TOKEN}, text=ADMIN_TOKEN)
        return FakeResponse(500, text=f"{CITIZEN_PASSWORD} {ADMIN_TOKEN} {ADMIN_PASSWORD}")

    monkeypatch.setattr(keycloak.requests, "post", post)
    result = make_client().provision_citizen(UIN, FULL_NAME, EMAIL, CITIZEN_PASSWORD)
    assert result.ok is False

    logged = caplog.text
    assert CITIZEN_PASSWORD not in logged
    assert ADMIN_PASSWORD not in logged
    assert ADMIN_TOKEN not in logged


def test_service_account_token_uses_the_application_realm(monkeypatch, caplog):
    caplog.set_level(logging.DEBUG, logger="register_id.keycloak")
    secret = "service-account-secret"
    seen: dict[str, Any] = {}

    def post(url, data=None, json=None, headers=None, timeout=None):
        seen["url"] = url
        seen["data"] = data
        return FakeResponse(401, text=secret)

    monkeypatch.setattr(keycloak.requests, "post", post)
    client = keycloak.KeycloakBridgeClient(
        base_url="http://keycloak.test/auth",
        admin_user="",
        admin_pass="",
        realm="mosip",
        client_id="register-id",
        client_secret=secret,
    )
    assert client.get_admin_token() is None
    assert seen["url"] == "http://keycloak.test/auth/realms/mosip/protocol/openid-connect/token"
    assert seen["data"]["grant_type"] == "client_credentials"
    assert seen["data"]["client_id"] == "register-id"
    assert "password" not in seen["data"]
    assert secret not in caplog.text


def test_face_login_accepts_staff_and_rejects_disabled_or_email_usernames(monkeypatch):
    def post(url, data=None, json=None, headers=None, timeout=None):
        if url.endswith("/protocol/openid-connect/token"):
            return FakeResponse(200, {"access_token": ADMIN_TOKEN})
        raise AssertionError(f"unexpected POST {url}")

    users = {
        "citizen": user_record([UIN], username=UIN) | {"enabled": True},
        "officer": user_record([UIN], username=UIN, user_id="officer-1") | {"enabled": True},
        "disabled": user_record([UIN], username=UIN) | {"enabled": False},
        "email": user_record([UIN], username="officer1@example.com") | {"enabled": True},
    }
    current = "citizen"

    def get(url, params=None, headers=None, timeout=None):
        if url.endswith("/users"):
            return FakeResponse(200, [users[current]])
        raise AssertionError(url)

    monkeypatch.setattr(keycloak.requests, "post", post)
    monkeypatch.setattr(keycloak.requests, "get", get)
    bridge = make_client()
    assert bridge.citizen_login_username(UIN) == keycloak.CitizenLoginLookup("ready", UIN)
    # Officers and admins are citizens with a role. They log in the same way.
    current = "officer"
    assert bridge.citizen_login_username(UIN) == keycloak.CitizenLoginLookup("ready", UIN)
    current = "disabled"
    assert bridge.citizen_login_username(UIN).status == "rejected"
    current = "email"
    assert bridge.citizen_login_username(UIN).status == "rejected"


def _scalar_items(value: Any, key: str = ""):
    if isinstance(value, dict):
        for child_key, child in value.items():
            yield from _scalar_items(child, str(child_key))
    elif isinstance(value, list):
        for child in value:
            yield from _scalar_items(child, key)
    else:
        yield key, value


def test_face_login_user_has_no_password(monkeypatch):
    calls: list[dict] = []

    def post(url: str, data=None, json=None, headers=None, timeout=None):
        if url.endswith("/protocol/openid-connect/token"):
            return FakeResponse(200, {"access_token": ADMIN_TOKEN})
        calls.append(json)
        return FakeResponse(201)

    monkeypatch.setattr(keycloak.requests, "post", post)
    result = make_client().provision_citizen(UIN, FULL_NAME, "", None)

    assert result.ok is True
    assert calls[0]["username"] == UIN
    assert calls[0]["attributes"] == {"uin": [UIN]}
    assert "credentials" not in calls[0]
    assert "email" not in calls[0]



def test_face_login_user_records_whether_it_has_a_face(monkeypatch):
    calls: list[dict] = []

    def post(url: str, data=None, json=None, headers=None, timeout=None):
        if url.endswith("/protocol/openid-connect/token"):
            return FakeResponse(200, {"access_token": ADMIN_TOKEN})
        calls.append(json)
        return FakeResponse(201)

    monkeypatch.setattr(keycloak.requests, "post", post)
    assert make_client().provision_citizen(UIN, FULL_NAME, "", None, face=True)
    assert make_client().provision_citizen(UIN, FULL_NAME, "", None, face=False)

    assert calls[0]["attributes"] == {"uin": [UIN], "face": ["true"]}
    assert calls[1]["attributes"] == {"uin": [UIN], "face": ["false"]}


def test_set_face_keeps_the_uin_and_sends_no_credentials(monkeypatch):
    stored = {"id": "user-1", "username": UIN, "enabled": True,
              "attributes": {"uin": [UIN], "face": ["true"]}, "credentials": [{"type": "password"}]}
    sent: list[dict] = []

    def post(url, data=None, json=None, headers=None, timeout=None):
        return FakeResponse(200, {"access_token": ADMIN_TOKEN})

    def get(url, params=None, headers=None, timeout=None):
        return FakeResponse(200, [stored])

    def put(url, json=None, headers=None, timeout=None):
        sent.append(json)
        return FakeResponse(204)

    monkeypatch.setattr(keycloak.requests, "post", post)
    monkeypatch.setattr(keycloak.requests, "get", get)
    monkeypatch.setattr(keycloak.requests, "put", put)
    result = make_client().set_face(UIN, False)

    assert result.ok is True
    assert sent[0]["attributes"] == {"uin": [UIN], "face": ["false"]}
    assert sent[0]["enabled"] is True
    assert "credentials" not in sent[0]


def test_set_face_without_a_realm_user_is_done(monkeypatch):
    monkeypatch.setattr(keycloak.requests, "post", lambda *a, **k: FakeResponse(200, {"access_token": ADMIN_TOKEN}))
    monkeypatch.setattr(keycloak.requests, "get", lambda *a, **k: FakeResponse(200, []))

    result = make_client().set_face(UIN, False)

    assert result.ok is True
    assert result.detail == "no realm user"

class FakeRealm:
    """A realm with users, realm roles, and role mappings, behind the admin API."""

    ROLES = {name: {"id": f"role-{name}", "name": name} for name in ("officer", "admin", "offline_access")}

    def __init__(self, users: list[dict[str, Any]], held: dict[str, set[str]]):
        self.users = users
        self.held = held
        self.calls: list[tuple[str, str]] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        realm = "http://keycloak.test/auth/admin/realms/mosip"

        def get(url, params=None, headers=None, timeout=None):
            self.calls.append(("get", url))
            if url == f"{realm}/users":
                if params and "username" in params:
                    return FakeResponse(200, [u for u in self.users if u["username"] == params["username"]])
                first, size = int(params["first"]), int(params["max"])
                return FakeResponse(200, self.users[first:first + size])
            user_id = url.split("/users/")[1].split("/")[0]
            mine = self.held.setdefault(user_id, set())
            if url.endswith("/available"):
                return FakeResponse(200, [r for n, r in self.ROLES.items() if n not in mine])
            return FakeResponse(200, [self.ROLES[n] for n in sorted(mine)])

        def post(url, data=None, json=None, headers=None, timeout=None):
            if url.endswith("/protocol/openid-connect/token"):
                return FakeResponse(200, {"access_token": ADMIN_TOKEN})
            self.calls.append(("post", url))
            user_id = url.split("/users/")[1].split("/")[0]
            self.held.setdefault(user_id, set()).update(r["name"] for r in json)
            return FakeResponse(204)

        def delete(url, json=None, headers=None, timeout=None):
            self.calls.append(("delete", url))
            user_id = url.split("/users/")[1].split("/")[0]
            self.held[user_id] -= {r["name"] for r in json}
            return FakeResponse(204)

        monkeypatch.setattr(keycloak.requests, "get", get)
        monkeypatch.setattr(keycloak.requests, "post", post)
        monkeypatch.setattr(keycloak.requests, "delete", delete)


def face_user(uin: str, user_id: str, first: str = "Khin", enabled: bool = True) -> dict[str, Any]:
    return {"id": user_id, "username": uin, "firstName": first, "lastName": "Test",
            "enabled": enabled, "attributes": {"uin": [uin]}}


def test_staff_list_pages_through_users_and_keeps_face_login_staff(monkeypatch):
    users = [face_user(f"50{n:08d}", f"u{n}") for n in range(150)]
    users.append({"id": "old", "username": "officer1@register.test", "enabled": True, "attributes": {}})
    held = {"u3": {"officer"}, "u120": {"admin", "officer"}, "old": {"officer"}}
    realm = FakeRealm(users, held)
    realm.install(monkeypatch)
    staff = make_client().list_staff()
    assert staff == [
        {"uin": "5000000120", "name": "Khin Test", "role": "admin"},
        {"uin": "5000000003", "name": "Khin Test", "role": "officer"},
    ]
    assert not any("old/role-mappings" in url for _, url in realm.calls)


def test_set_staff_role_keeps_one_role_and_removes_both(monkeypatch):
    realm = FakeRealm([face_user(UIN, "u1")], {"u1": {"officer", "offline_access"}})
    realm.install(monkeypatch)
    client = make_client()
    assert client.set_staff_role(UIN, "admin") == "ok"
    assert realm.held["u1"] == {"admin", "offline_access"}
    assert client.set_staff_role(UIN, "admin") == "ok"
    assert client.set_staff_role(UIN, None) == "ok"
    assert realm.held["u1"] == {"offline_access"}


@pytest.mark.parametrize("user", [
    None,
    face_user(UIN, "u1", enabled=False),
    {"id": "u1", "username": UIN, "enabled": True, "attributes": {}},
])
def test_set_staff_role_needs_an_enabled_face_login_user(monkeypatch, user):
    realm = FakeRealm([user] if user else [], {})
    realm.install(monkeypatch)
    assert make_client().set_staff_role(UIN, "officer") == "no-login"
    assert not any(method != "get" for method, _ in realm.calls)


def test_staff_roles_without_keycloak_are_unavailable():
    client = make_client(base_url="")
    assert client.list_staff() is None
    assert client.set_staff_role(UIN, "officer") == "unavailable"
