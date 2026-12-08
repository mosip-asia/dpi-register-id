"""
Keycloak IAM provisioning client for register_id.

Synchronizes enrolled citizens into Keycloak with a UIN attribute and the
credential the citizen chose. This client does not decide biometric validity,
so it never writes attributes.individualBiometrics.
"""

import logging
import os
import time
from dataclasses import dataclass
from typing import Any

import requests

from register_id.idrepo_client import (
    _http_attempts,
    _http_backoff,
    _http_timeout,
    inprocess_fallback_enabled,
)

logger = logging.getLogger(__name__)

def _configured(name: str, default: str) -> str:
    """Blank environment values keep the local default. Compose passes empty strings."""
    value = os.getenv(name, "").strip()
    return (value or default).rstrip("/")


KEYCLOAK_URL = _configured("KEYCLOAK_URL", "http://localhost:8080/auth")
# Browser redirects use the public host. Admin API calls use the in-cluster host.
# KEYCLOAK_URL fills a missing host only while local in-process fallback is on.


def _scoped_keycloak_url(name: str) -> str:
    specific = _configured(name, "")
    if specific:
        return specific
    if inprocess_fallback_enabled():
        return KEYCLOAK_URL
    return ""


KEYCLOAK_PUBLIC_URL = _scoped_keycloak_url("KEYCLOAK_PUBLIC_URL")
KEYCLOAK_INTERNAL_URL = _scoped_keycloak_url("KEYCLOAK_INTERNAL_URL")
KEYCLOAK_REALM = os.getenv("KEYCLOAK_REALM", "mosip")
# User attribute the Keycloak login flow reads to offer face ("true") or password ("false").
FACE_ATTRIBUTE = "face"


def _keycloak_call(method: str, url: str, *, idempotent: bool = False, **kwargs):
    """POST and PUT run once. Idempotent GETs use the shared MOSIP retry budget."""
    attempts = _http_attempts(idempotent)
    delay = _http_backoff()
    kwargs["timeout"] = _http_timeout()
    call = getattr(requests, method)
    for attempt in range(attempts):
        try:
            return call(url, **kwargs)
        except requests.RequestException:
            if attempt + 1 >= attempts:
                raise
            if delay:
                time.sleep(delay)
                delay = min(delay * 2, 5.0)




@dataclass
class CitizenLoginLookup:
    """Whether this UIN may complete a face login.

    ``ready`` carries the Keycloak username. ``rejected`` is a missing or disabled
    user, or one whose username is not the UIN. ``unavailable`` means the admin API could not be asked.
    """

    status: str
    username: str = ""


@dataclass
class ProvisionResult(int):
    """Outcome of provision_citizen.

    Stored as 0 or 1. Truth tests follow ok.
    """

    ok: bool
    created: bool
    detail: str
    retryable: bool = False

    def __new__(cls, ok: bool, created: bool, detail: str, retryable: bool = False):
        return int.__new__(cls, 1 if ok else 0)

    def __bool__(self) -> bool:
        return self.ok


class KeycloakBridgeClient:
    """
    Manages OAuth2 token exchange and user provisioning with Keycloak IAM.
    """

    def __init__(
        self,
        base_url: str = KEYCLOAK_INTERNAL_URL,
        admin_user: str = "",
        admin_pass: str = "",
        realm: str = KEYCLOAK_REALM,
        client_id: str = "",
        client_secret: str = "",
    ):
        self.base_url = base_url.rstrip("/") if base_url else ""
        self.admin_user = admin_user
        self.admin_pass = admin_pass
        self.realm = realm
        self.client_id = client_id
        self.client_secret = client_secret
        self._token_unreachable = False

    def get_admin_token(self) -> str | None:
        """
        Token for the Keycloak admin API.

        Only a confidential client on KEYCLOAK_REALM is accepted. The master
        password grant is not used. The token and the secret are never logged.
        The client needs realm-management manage-users and view-users, and the
        secret is supplied per deployment.
        """
        if not (self.client_id and self.client_secret):
            self._token_unreachable = False
            logger.warning("Keycloak service-account token unavailable: configuration incomplete.")
            return None
        return self._client_credentials_token()

    def _client_credentials_token(self) -> str | None:
        """Confidential-client token on the application realm, not master admin-cli."""
        if not self.base_url or not self.realm:
            logger.warning("Keycloak service-account token unavailable: configuration incomplete.")
            return None
        token_url = f"{self.base_url}/realms/{self.realm}/protocol/openid-connect/token"
        self._token_unreachable = False
        try:
            res = _keycloak_call(
                "post",
                token_url,
                idempotent=False,
                data={
                    "client_id": self.client_id,
                    "client_secret": self.client_secret,
                    "grant_type": "client_credentials",
                },
            )
        except requests.RequestException:
            self._token_unreachable = True
            logger.warning("Keycloak server unreachable at %s", token_url)
            return None
        if res.status_code != 200:
            logger.warning("Keycloak service-account token failed with status %s", res.status_code)
            return None
        try:
            body = res.json()
        except ValueError:
            logger.warning("Keycloak service-account token response was not JSON.")
            return None
        token = body.get("access_token") if isinstance(body, dict) else None
        if not token:
            logger.warning("Keycloak service-account token response did not include an access token.")
            return None
        return str(token)

    def provision_citizen(
        self,
        uin: str,
        full_name: str,
        email: str,
        password: str | None,
        face: bool | None = None,
    ) -> ProvisionResult:
        """
        Creates a citizen user. A Keycloak 409 means that account already exists.
        face sets the user attribute the login flow uses to choose face or password.
        The password is not reset.

        password is the credential the citizen chose. There is no default.
        It is sent only in a Keycloak credential payload and is never logged.
        None creates a face-login user with no password.
        """
        if not self.base_url or not self.realm:
            return ProvisionResult(False, False, "keycloak is not configured")

        admin_token = self.get_admin_token()
        if not admin_token:
            return ProvisionResult(
                False,
                False,
                "admin token unavailable",
                retryable=self._token_unreachable,
            )

        username = uin
        payload = _user_payload(uin, full_name, email, username, password, face)
        users_url = f"{self.base_url}/admin/realms/{self.realm}/users"
        headers = _auth_headers(admin_token)

        try:
            res = _keycloak_call(
                "post",
                users_url,
                idempotent=False,
                json=payload,
                headers=headers,
            )
        except requests.RequestException:
            logger.error("Keycloak user creation request failed")
            return ProvisionResult(False, False, "network error", retryable=True)

        if res.status_code == 201:
            logger.info("Citizen %s created in Keycloak realm %s", uin, self.realm)
            return ProvisionResult(True, True, "created")

        if res.status_code == 409:
            logger.info("Citizen %s already exists in Keycloak realm %s", uin, self.realm)
            return ProvisionResult(False, False, "account already exists")

        logger.warning("Keycloak user creation returned status %s", res.status_code)
        return ProvisionResult(False, False, f"keycloak status {res.status_code}")

    def set_login_enabled(self, uin: str, email: str, enabled: bool) -> ProvisionResult:
        """
        Enable or disable the realm user whose uin attribute matches.

        No realm user is a completed disable: there is no login to turn off.
        A missing admin token or a network error is not success.
        """
        if not self.base_url or not self.realm:
            return ProvisionResult(False, False, "keycloak is not configured")
        admin_token = self.get_admin_token()
        if not admin_token:
            return ProvisionResult(False, False, "admin token unavailable")

        del email

        def change(payload: dict[str, Any]) -> None:
            payload["enabled"] = enabled

        return self._update_uin_user(admin_token, uin, change, missing_ok=not enabled, done="enabled updated")

    def set_face(self, uin: str, has_face: bool) -> ProvisionResult:
        """Set the face attribute: the login flow offers face when it is true, password when false."""
        if not self.base_url or not self.realm:
            return ProvisionResult(False, False, "keycloak is not configured")
        admin_token = self.get_admin_token()
        if not admin_token:
            return ProvisionResult(False, False, "admin token unavailable")

        def change(payload: dict[str, Any]) -> None:
            attributes = dict(payload.get("attributes") or {})
            attributes[FACE_ATTRIBUTE] = ["true" if has_face else "false"]
            payload["attributes"] = attributes

        return self._update_uin_user(admin_token, uin, change, missing_ok=True, done="face updated")

    def _update_uin_user(self, admin_token: str, uin: str, change, *, missing_ok: bool, done: str) -> ProvisionResult:
        """Find the one realm user carrying this UIN, apply change, and PUT it back."""
        users_url = f"{self.base_url}/admin/realms/{self.realm}/users"
        headers = _auth_headers(admin_token)
        try:
            res = _keycloak_call(
                "get",
                users_url,
                idempotent=True,
                params={"q": f"uin:{uin}"},
                headers=headers,
            )
        except requests.RequestException:
            logger.error("Keycloak user lookup request failed")
            return ProvisionResult(False, False, "network error")
        if res.status_code != 200:
            return ProvisionResult(False, False, "user lookup failed")
        try:
            body = res.json()
        except ValueError:
            return ProvisionResult(False, False, "user lookup failed")
        matches = [
            user
            for user in body
            if isinstance(user, dict) and _uin_state(user, uin) == "match"
        ] if isinstance(body, list) else []
        if len(matches) > 1:
            return ProvisionResult(False, False, "multiple realm users")
        if not matches:
            return ProvisionResult(missing_ok, False, "no realm user")
        user = matches[0]
        user_id = user.get("id")
        if not user_id:
            return ProvisionResult(False, False, "existing user id missing")
        # PUT replaces the user. Send the current representation with one change
        # so the uin attribute is not cleared. Never send credentials.
        payload = {key: value for key, value in user.items() if key != "credentials"}
        change(payload)
        try:
            updated = _keycloak_call(
                "put",
                f"{users_url}/{user_id}",
                idempotent=False,
                json=payload,
                headers=headers,
            )
        except requests.RequestException:
            logger.error("Keycloak user update failed")
            return ProvisionResult(False, False, "network error")
        if updated.status_code in (200, 204):
            return ProvisionResult(True, False, done)
        return ProvisionResult(False, False, f"keycloak status {updated.status_code}")

    def login_enabled(self, uin: str) -> bool | None:
        """True or False for the realm user carrying this UIN. None: no user, or Keycloak not reachable."""
        if not self.base_url or not self.realm:
            return None
        admin_token = self.get_admin_token()
        if not admin_token:
            return None
        try:
            res = _keycloak_call(
                "get",
                f"{self.base_url}/admin/realms/{self.realm}/users",
                idempotent=True,
                params={"q": f"uin:{uin}"},
                headers=_auth_headers(admin_token),
            )
            body = res.json() if res.status_code == 200 else None
        except (requests.RequestException, ValueError):
            logger.error("Keycloak login state lookup failed")
            return None
        if not isinstance(body, list):
            return None
        matches = [u for u in body if isinstance(u, dict) and _uin_state(u, uin) == "match"]
        if len(matches) != 1:
            return None
        return matches[0].get("enabled") is True

    def citizen_login_username(self, uin: str) -> CitizenLoginLookup:
        """
        Username for a face login.

        The realm user must carry this UIN, be enabled, and use the UIN as the
        username. Officers and admins log in the same way: they are citizens
        with a role. This method does not create a user and does not send a credential.
        """
        if not self.base_url or not self.realm:
            return CitizenLoginLookup("unavailable")
        admin_token = self.get_admin_token()
        if not admin_token:
            return CitizenLoginLookup("unavailable")
        users_url = f"{self.base_url}/admin/realms/{self.realm}/users"
        headers = _auth_headers(admin_token)
        try:
            res = _keycloak_call(
                "get",
                users_url,
                idempotent=True,
                params={"q": f"uin:{uin}"},
                headers=headers,
            )
        except requests.RequestException:
            logger.error("Keycloak user lookup request failed")
            return CitizenLoginLookup("unavailable")
        if res.status_code != 200:
            return CitizenLoginLookup("unavailable")
        try:
            body = res.json()
        except ValueError:
            return CitizenLoginLookup("unavailable")
        matches = [
            user
            for user in body
            if isinstance(user, dict) and _uin_state(user, uin) == "match"
        ] if isinstance(body, list) else []
        if len(matches) != 1:
            return CitizenLoginLookup("rejected")
        user = matches[0]
        username = user.get("username")
        user_id = user.get("id")
        if not isinstance(username, str) or username != uin or not user_id:
            return CitizenLoginLookup("rejected")
        if user.get("enabled") is not True:
            return CitizenLoginLookup("rejected")
        return CitizenLoginLookup("ready", username)

    def list_staff(self) -> list[dict[str, str]] | None:
        """
        Realm users with the officer or admin role, as {uin, name, role}.

        Only users whose username is their UIN are listed: they are the ones who
        can log in with ID number + face. The service account has manage-users
        and view-users only, so each user's realm role mappings are read one by
        one. None means Keycloak could not be asked.
        """
        realm_url = self._realm_url()
        admin_token = self.get_admin_token() if realm_url else None
        if not admin_token:
            return None
        headers = _auth_headers(admin_token)
        staff: list[dict[str, str]] = []
        first = 0
        try:
            while True:
                res = _keycloak_call(
                    "get",
                    f"{realm_url}/users",
                    idempotent=True,
                    params={"first": first, "max": _USER_PAGE},
                    headers=headers,
                )
                if res.status_code != 200:
                    return None
                page = res.json()
                if not isinstance(page, list):
                    return None
                for user in page:
                    if not isinstance(user, dict) or not _uin_login_user(user):
                        continue
                    names = self._realm_role_names(realm_url, user["id"], headers)
                    if names is None:
                        return None
                    role = _staff_role(names)
                    if role:
                        staff.append({"uin": user["username"], "name": _display_name(user), "role": role})
                if len(page) < _USER_PAGE:
                    break
                first += _USER_PAGE
        except (requests.RequestException, ValueError):
            logger.error("Keycloak staff list request failed")
            return None
        staff.sort(key=lambda row: (row["role"] != "admin", row["name"].casefold(), row["uin"]))
        return staff

    def staff_role(self, uin: str) -> str | None:
        """ "admin", "officer", or "" for the login user with this UIN. None: Keycloak not reachable."""
        realm_url = self._realm_url()
        admin_token = self.get_admin_token() if realm_url else None
        if not admin_token:
            return None
        headers = _auth_headers(admin_token)
        try:
            res = _keycloak_call(
                "get",
                f"{realm_url}/users",
                idempotent=True,
                params={"username": uin, "exact": "true"},
                headers=headers,
            )
            if res.status_code != 200:
                return None
            user = _exact_user(res.json(), uin)
            if user is None or not user.get("id"):
                return ""
            names = self._realm_role_names(realm_url, user["id"], headers)
        except (requests.RequestException, ValueError):
            logger.error("Keycloak staff role lookup failed")
            return None
        return None if names is None else _staff_role(names)

    def set_staff_role(self, uin: str, role: str | None) -> str:
        """
        Give this UIN exactly one staff role, or none when role is None.

        Returns "ok", "no-login" (no enabled realm user with username = UIN), or
        "unavailable". The other staff role is removed, so a user never holds both.
        """
        if role not in (None, *STAFF_ROLES):
            raise ValueError("role must be officer, admin or None")
        realm_url = self._realm_url()
        admin_token = self.get_admin_token() if realm_url else None
        if not admin_token:
            return "unavailable"
        headers = _auth_headers(admin_token)
        try:
            res = _keycloak_call(
                "get",
                f"{realm_url}/users",
                idempotent=True,
                params={"username": uin, "exact": "true"},
                headers=headers,
            )
            if res.status_code != 200:
                return "unavailable"
            user = _exact_user(res.json(), uin)
            if user is None or not _uin_login_user(user) or user.get("enabled") is not True:
                return "no-login"
            mappings = f"{realm_url}/users/{user['id']}/role-mappings/realm"
            held = _keycloak_call("get", mappings, idempotent=True, headers=headers)
            available = _keycloak_call("get", f"{mappings}/available", idempotent=True, headers=headers)
            if held.status_code != 200 or available.status_code != 200:
                return "unavailable"
            held_roles = {r["name"]: r for r in held.json() if isinstance(r, dict) and r.get("name")}
            free_roles = {r["name"]: r for r in available.json() if isinstance(r, dict) and r.get("name")}
            remove = [held_roles[name] for name in STAFF_ROLES if name in held_roles and name != role]
            if remove:
                gone = _keycloak_call("delete", mappings, headers=headers, json=remove)
                if gone.status_code not in (200, 204):
                    return "unavailable"
            if role and role not in held_roles:
                if role not in free_roles:
                    logger.error("Keycloak realm has no %s role to give", role)
                    return "unavailable"
                added = _keycloak_call("post", mappings, headers=headers, json=[free_roles[role]])
                if added.status_code not in (200, 204):
                    return "unavailable"
        except (requests.RequestException, ValueError, KeyError, TypeError):
            logger.error("Keycloak staff role request failed")
            return "unavailable"
        return "ok"

    def _realm_url(self) -> str:
        if not self.base_url or not self.realm:
            return ""
        return f"{self.base_url}/admin/realms/{self.realm}"

    def _realm_role_names(self, realm_url: str, user_id: str, headers: dict[str, str]) -> set[str] | None:
        res = _keycloak_call(
            "get", f"{realm_url}/users/{user_id}/role-mappings/realm", idempotent=True, headers=headers
        )
        if res.status_code != 200:
            return None
        body = res.json()
        if not isinstance(body, list):
            return None
        return {str(r.get("name")) for r in body if isinstance(r, dict)}


STAFF_ROLES = ("officer", "admin")
_USER_PAGE = 100


def _uin_login_user(user: dict[str, Any]) -> bool:
    """A user who logs in with ID number + face: username is the UIN and the uin attribute matches."""
    username = user.get("username")
    return bool(user.get("id")) and isinstance(username, str) and bool(username) and _uin_state(user, username) == "match"


def _staff_role(names: set[str]) -> str:
    if "admin" in names:
        return "admin"
    if "officer" in names:
        return "officer"
    return ""


def _display_name(user: dict[str, Any]) -> str:
    parts = [str(user.get("firstName") or "").strip(), str(user.get("lastName") or "").strip()]
    return " ".join(part for part in parts if part)


def _auth_headers(token: str) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def _user_payload(
    uin: str,
    full_name: str,
    email: str,
    username: str,
    password: str | None,
    face: bool | None = None,
) -> dict[str, Any]:
    name_parts = full_name.strip().split()
    first_name = name_parts[0] if name_parts else "Citizen"
    last_name = " ".join(name_parts[1:]) if len(name_parts) > 1 else "Citizen"
    payload: dict[str, Any] = {
        "username": username,
        "firstName": first_name,
        "lastName": last_name,
        "enabled": True,
        "attributes": {"uin": [uin]},
    }
    if face is not None:
        payload["attributes"][FACE_ATTRIBUTE] = ["true" if face else "false"]
    if email:
        payload["email"] = email
    if password is not None:
        payload["credentials"] = [
            {
                "type": "password",
                "value": password,
                "temporary": False,
            }
        ]
    return payload


def _exact_user(body: Any, username: str) -> dict[str, Any] | None:
    if not isinstance(body, list):
        return None
    wanted = username.casefold()
    matches = [
        user
        for user in body
        if isinstance(user, dict) and str(user.get("username", "")).casefold() == wanted
    ]
    if len(matches) != 1:
        return None
    return matches[0]


def _uin_state(user: dict[str, Any], uin: str) -> str:
    attributes = user.get("attributes")
    if not isinstance(attributes, dict) or "uin" not in attributes:
        return "missing"
    raw = attributes.get("uin")
    if isinstance(raw, str):
        values = [raw]
    elif isinstance(raw, list):
        values = raw
    else:
        return "missing"
    cleaned = [str(item).strip() for item in values if item is not None and str(item).strip()]
    if not cleaned:
        return "missing"
    if all(value == uin for value in cleaned):
        return "match"
    return "mismatch"


_keycloak_client: KeycloakBridgeClient | None = None


def get_keycloak_client() -> KeycloakBridgeClient:
    global _keycloak_client
    if _keycloak_client is None:
        _keycloak_client = KeycloakBridgeClient(
            client_id=os.getenv("KEYCLOAK_ADMIN_CLIENT_ID", ""),
            client_secret=os.getenv("KEYCLOAK_ADMIN_CLIENT_SECRET", ""),
        )
    return _keycloak_client
