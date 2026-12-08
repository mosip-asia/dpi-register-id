"""
HTTP REST Client for MOSIP Identity Repository (IDRepo).

Strictly communicates with the MOSIP IDRepo REST API interface:
- POST /idrepository/v1/identity/ (Standard MOSIP JSON envelope + CBEFF XML document)
- GET /idrepository/v1/identity/idvid/{uin}
- PATCH /idrepository/v1/identity/ (UIN in request.identity; name, email, or a replaced face)
- GET /idrepository/v1/identity/ (list; the mock only. The real IDRepo has no list.)
- GET /v1/idgenerator/uin

Never touches or queries the database directly. Supports transparent in-process
fallback for offline developer workstations and automated CI testing.
"""

import base64
import json
import logging
import os
import random
import re
import time
from datetime import datetime, timezone
from typing import Any

import requests

logger = logging.getLogger(__name__)

def _configured(name: str, default: str) -> str:
    """Blank environment values keep the local default. Compose passes empty strings."""
    value = os.getenv(name, "").strip()
    return (value or default).rstrip("/")


MOSIP_IDREPO_BASE_URL = _configured("MOSIP_IDREPO_BASE_URL", "http://localhost:8081")
# Refresh the Keycloak access token this many seconds before expires_in.
_TOKEN_REFRESH_SKEW_SECONDS = 30


def inprocess_fallback_enabled() -> bool:
    """Local compose sets this true. The shipped image leaves it unset, which is off."""
    raw = os.getenv("IDREPO_INPROCESS_FALLBACK")
    if raw is None or not raw.strip():
        return False
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _parse_embedding(value: Any) -> Any:
    """Decode a template vector when the wire format stored it as JSON text."""
    if isinstance(value, str):
        try:
            return json.loads(value)
        except (json.JSONDecodeError, TypeError):
            return value
    return value


def _record_matches(record: dict[str, Any], digits: str, key: str) -> bool:
    stored = str(record.get("uin") or key)
    stored_digits = re.sub(r"[\s-]", "", stored)
    if digits.isdigit() and stored_digits.isdigit():
        return stored_digits == digits
    return stored == key


def _record_from_read_response(
    data: dict[str, Any],
    uin: str,
    include_biometrics: bool = False,
) -> dict[str, Any]:
    """Map a MOSIP GetIdentity envelope onto demographics. Vectors are not copied."""
    resp = data.get("response") or {}
    identity = resp.get("identity") or {}
    documents = resp.get("documents") or []

    full_name_raw = identity.get("fullName", "")
    if isinstance(full_name_raw, list) and len(full_name_raw) > 0:
        full_name = full_name_raw[0].get("value", "")
    else:
        full_name = str(full_name_raw)

    record = {
        "uin": identity.get("UIN", uin),
        "full_name": full_name,
        "email": identity.get("email"),
        "created_at": identity.get("createdAt"),
        "status": identity.get("recordStatus") or "draft",
        "login_disabled": bool(identity.get("loginDisabled", False)),
    }
    if not include_biometrics:
        return record

    cbeff_xml = None
    for doc in documents:
        if doc.get("category") == "individualBiometrics":
            b64val = doc.get("value", "")
            try:
                padded = b64val + "=" * (-len(b64val) % 4)
                cbeff_xml = base64.urlsafe_b64decode(padded).decode("utf-8")
            except Exception:
                cbeff_xml = b64val
            break

    record["face_image"] = identity.get("faceImage")
    record["cbeff_xml"] = cbeff_xml
    return record


def _summary_from_item(item: dict[str, Any]) -> dict[str, Any]:
    """List rows stay demographic. Face bytes and CBEFF are not copied."""
    return {
        "uin": item["uin"],
        "full_name": item["fullName"],
        "email": item.get("email"),
        "created_at": item.get("createdAt"),
        "status": item.get("recordStatus") or "draft",
        "login_disabled": bool(item.get("loginDisabled", False)),
    }


def _enroll_failure_summary(response) -> str:
    """HTTP status and MOSIP error codes. The body can echo face bytes and CBEFF."""
    status = getattr(response, "status_code", None)
    codes: list[str] = []
    try:
        data = response.json()
    except Exception:
        data = None
    errors = None
    if isinstance(data, dict):
        errors = data.get("errors")
        if not errors and isinstance(data.get("detail"), dict):
            errors = data["detail"].get("errors")
    if isinstance(errors, list):
        for err in errors:
            if isinstance(err, dict) and err.get("errorCode"):
                codes.append(str(err["errorCode"]))
    if codes:
        return f"MOSIP IDRepo returned HTTP {status}: {', '.join(codes)}"
    return f"MOSIP IDRepo returned HTTP {status}"


def _failure_message(response) -> str:
    try:
        data = response.json()
    except Exception:
        return f"MOSIP IDRepo returned HTTP {response.status_code}"
    errors = data.get("errors")
    if not errors and isinstance(data.get("detail"), dict):
        errors = data["detail"].get("errors")
    if errors:
        messages = []
        for err in errors:
            if isinstance(err, dict):
                messages.append(err.get("message", str(err)))
            else:
                messages.append(str(err))
        return "; ".join(messages)
    return f"MOSIP IDRepo returned HTTP {response.status_code}"


def _http_timeout() -> float:
    raw = os.getenv("MOSIP_HTTP_TIMEOUT", "10").strip()
    try:
        value = float(raw)
    except ValueError:
        value = 10.0
    return min(max(value, 0.2), 60.0)


def _http_attempts(idempotent: bool) -> int:
    if not idempotent:
        return 1
    raw = os.getenv("MOSIP_HTTP_RETRIES", "2").strip()
    try:
        retries = int(raw)
    except ValueError:
        retries = 2
    return min(max(retries, 0), 5) + 1


def _http_backoff() -> float:
    raw = os.getenv("MOSIP_HTTP_BACKOFF_SECONDS", "0.2").strip()
    try:
        value = float(raw)
    except ValueError:
        value = 0.2
    return min(max(value, 0.0), 5.0)


def _uin_from_generator(response) -> str:
    if response is None or getattr(response, "status_code", None) != 200:
        return ""
    try:
        data = response.json()
    except Exception:
        return ""
    body = data.get("response") if isinstance(data, dict) else None
    if isinstance(body, dict) and body.get("uin"):
        return str(body["uin"])
    return ""


def _templates_from_body(data: dict[str, Any]) -> list[dict[str, Any]]:
    rows = data.get("templates") or []
    parsed = []
    for row in rows:
        template = {
            "sector": row.get("sector"),
            "embedding": _parse_embedding(row.get("embedding")),
        }
        if row.get("engine"):
            template["engine"] = row["engine"]
        parsed.append(template)
    return parsed


class IDRepoClient:
    """
    Client for interacting with the MOSIP IDRepo service over HTTP REST.
    """

    def __init__(self, base_url: str | None = None, enable_inprocess_fallback: bool | None = None):
        self.base_url = (base_url or MOSIP_IDREPO_BASE_URL).rstrip("/")
        if enable_inprocess_fallback is None:
            enable_inprocess_fallback = inprocess_fallback_enabled()
        self.enable_inprocess_fallback = enable_inprocess_fallback
        self.last_error: str | None = None
        # 503 when the backend cannot be reached, 502 when it rejects the call.
        self.last_status: int | None = None
        # Set only after a write succeeds. The mock name is never mosip-idrepo-rest.
        self.last_backend: str | None = None
        self._test_client = None
        self._token: str | None = None
        self._token_until: float = 0.0

    def _note_token_failure(self, message: str, status: int) -> None:
        """Remember why the IDRepo token step failed. The message is for logs, not the citizen."""
        self.last_error = message
        self.last_status = status

    def _mosip_token(self) -> str | None:
        """Keycloak client_credentials token for IDRepo. The secret and token are not logged."""
        client_id = os.getenv("IDREPO_CLIENT_ID", "").strip()
        client_secret = os.getenv("IDREPO_CLIENT_SECRET", "").strip()
        if not client_id or not client_secret:
            self._note_token_failure(
                "No IDRepo token: IDREPO_CLIENT_ID / IDREPO_CLIENT_SECRET is not set",
                503,
            )
            return None
        internal = os.getenv("KEYCLOAK_INTERNAL_URL", "").strip()
        if not internal:
            self._note_token_failure("Keycloak unreachable at KEYCLOAK_INTERNAL_URL", 503)
            return None
        now = time.monotonic()
        if self._token and now < self._token_until:
            return self._token

        realm = (
            os.getenv("IDREPO_KEYCLOAK_REALM", "").strip()
            or os.getenv("KEYCLOAK_REALM", "").strip()
            or "mosip"
        )
        url = f"{internal.rstrip('/')}/realms/{realm}/protocol/openid-connect/token"
        form = {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        }
        # A token POST is not retried on an HTTP error. One extra attempt covers a lost connection.
        response = None
        for attempt in range(2):
            try:
                response = requests.post(url, data=form, timeout=_http_timeout())
            except requests.RequestException:
                if attempt == 0:
                    delay = _http_backoff()
                    if delay:
                        time.sleep(delay)
                    continue
                self._note_token_failure("Keycloak unreachable at KEYCLOAK_INTERNAL_URL", 503)
                return None
            else:
                break
        if response is None:
            self._note_token_failure("Keycloak unreachable at KEYCLOAK_INTERNAL_URL", 503)
            return None
        if response.status_code == 401:
            self._note_token_failure("Keycloak rejected the IDRepo client (401)", 502)
            return None
        if response.status_code == 404:
            self._note_token_failure(f"Keycloak realm '{realm}' not found", 502)
            return None
        if response.status_code != 200:
            status = 502 if response.status_code < 500 else 503
            self._note_token_failure(f"Keycloak token endpoint returned status {response.status_code}", status)
            return None
        try:
            data = response.json()
        except ValueError:
            self._note_token_failure("Keycloak token response was not JSON", 502)
            return None
        token = data.get("access_token") if isinstance(data, dict) else None
        if not token:
            self._note_token_failure("Keycloak token response did not include an access token", 502)
            return None
        expires_in = data.get("expires_in") if isinstance(data, dict) else None
        try:
            lifetime = float(expires_in) - _TOKEN_REFRESH_SKEW_SECONDS
        except (TypeError, ValueError):
            lifetime = 0.0
        if lifetime < 0:
            lifetime = 0.0
        self._token = str(token)
        self._token_until = time.monotonic() + lifetime
        return self._token

    def _headers(self) -> dict[str, str]:
        """IDRepo takes the Keycloak access token as a cookie, matching the Kit eSignet journey."""
        headers = {"Content-Type": "application/json"}
        token = self._mosip_token()
        if token:
            headers["Cookie"] = f"Authorization={token}"
        return headers

    def _send(
        self,
        method: str,
        url: str,
        *,
        json_body: dict | None = None,
        params: dict | None = None,
        idempotent: bool = True,
        retries: int | None = None,
    ):
        """Call MOSIP. Idempotent calls retry with backoff. Connection loss is status 503."""
        if retries is None:
            attempts = _http_attempts(idempotent)
        else:
            attempts = min(max(int(retries), 0), 5) + 1
        delay = _http_backoff()
        last_response = None
        for attempt in range(attempts):
            try:
                call = {
                    "GET": requests.get,
                    "POST": requests.post,
                    "PATCH": requests.patch,
                    "DELETE": requests.delete,
                }[method]
                kwargs: dict[str, Any] = {"headers": self._headers(), "timeout": _http_timeout()}
                if method == "GET":
                    kwargs["params"] = params
                elif json_body is not None:
                    kwargs["json"] = json_body
                last_response = call(url, **kwargs)
            except Exception:
                self.last_status = 503
                last_response = None
            else:
                if last_response.status_code in (502, 503, 504):
                    self.last_status = 503
                elif last_response.status_code >= 400:
                    self.last_status = 502
                    return last_response
                else:
                    self.last_status = None
                    return last_response
            if attempt + 1 < attempts and delay:
                time.sleep(delay)
                delay = min(delay * 2, 5.0)
        self.last_status = 503
        return last_response

    def _idgenerator_base(self) -> str:
        """Kernel idgenerator. An empty URL uses that host only when fallback is off."""
        configured = os.getenv("MOSIP_IDGENERATOR_BASE_URL", "").strip().rstrip("/")
        if configured:
            return configured
        if self.enable_inprocess_fallback:
            return ""
        return "http://idgenerator.kernel"

    def _get_test_client(self):
        if self._test_client is None:
            from fastapi.testclient import TestClient
            from mock.idrepo.app import idrepo_app
            self._test_client = TestClient(idrepo_app)
        return self._test_client

    def _now_iso(self) -> str:
        """MOSIP requesttime: yyyy-MM-ddTHH:mm:ss.SSSZ in UTC. The real IDRepo rejects other forms (IDR-IDC-002)."""
        now = datetime.now(timezone.utc)
        return now.strftime("%Y-%m-%dT%H:%M:%S.") + f"{now.microsecond // 1000:03d}Z"

    def _make_rid(self) -> str:
        ts = datetime.now().strftime("%Y%m%d%H%M%S")
        seq = str(random.randint(10000, 89999))
        return f"1002510009{seq}{ts}"

    def check_health(self) -> dict[str, Any]:
        """
        Pings IDRepo /health endpoint.
        """
        for path in ("/health", "/actuator/health"):
            try:
                r = requests.get(f"{self.base_url}{path}", timeout=_http_timeout())
                if r.status_code != 200:
                    continue
                data = r.json()
                status = str(data.get("status", "")).upper()
                if status in ("UP", "OK"):
                    return data
            except Exception:
                continue

        if self.enable_inprocess_fallback:
            client = self._get_test_client()
            r = client.get("/health")
            if r.status_code == 200:
                data = r.json()
                data["mode"] = "in-process-mock"
                return data

        return {"status": "DOWN", "error": "Unable to connect to MOSIP IDRepo"}

    def generate_uin(self) -> str:
        """
        Allocate a UIN from the kernel idgenerator. A failed call does not invent a number.
        """
        self.last_status = None
        self.last_error = None
        # Production must present the IDRepo service token. No cookie, no invented UIN.
        # A token failure is not an idgenerator failure: keep the reason _mosip_token recorded.
        if not self.enable_inprocess_fallback and not self._mosip_token():
            if self.last_status not in (502, 503):
                self.last_status = 503
            if not self.last_error:
                self.last_error = "No IDRepo token: IDREPO_CLIENT_ID / IDREPO_CLIENT_SECRET is not set"
            return ""

        base = self._idgenerator_base()
        if base:
            response = self._send(
                "GET",
                f"{base}/v1/idgenerator/uin",
                retries=0,
            )
            uin = _uin_from_generator(response)
            if uin:
                self.last_status = None
                return uin
            if not self.enable_inprocess_fallback:
                self.last_status = 503
                self.last_error = "MOSIP idgenerator did not return a UIN"
                return ""

        if self.enable_inprocess_fallback:
            try:
                client = self._get_test_client()
                mock = client.get("/v1/idgenerator/uin")
                uin = _uin_from_generator(mock)
                if uin:
                    self.last_status = None
                    return uin
            except Exception as exc:
                logger.debug("In-process idgenerator failed: %s", exc)

        self.last_status = 503
        self.last_error = "MOSIP idgenerator did not return a UIN"
        return ""

    def add_identity(
        self,
        uin: str,
        full_name: str,
        email: str | None = None,
        face_image: str | None = None,
        cbeff_xml: str | None = None,
        templates: list | None = None,
        status: str | None = None,
        identity: dict[str, Any] | None = None,
        registration_id: str | None = None,
        date_of_birth: str = "",
        gender: str = "",
        phone: str = "",
        address_line1: str = "",
        address_line2: str = "",
        address_line3: str = "",
        region: str = "",
        province: str = "",
        city: str = "",
        zone: str = "",
        postal_code: str = "",
        reference_identity_number: str = "",
    ) -> bool:
        """
        Enrolls or updates an identity in MOSIP IDRepo via POST /idrepository/v1/identity/.

        Demographics stay in request.identity. Match vectors travel in request.templates
        and are not written onto the identity row.

        status is the registry record state: draft (default) or biometric.
        Omitting it leaves the record draft. Storing a face does not change that.
        """
        record_status = "draft" if status is None else status
        if record_status not in ("draft", "biometric"):
            self.last_error = "status must be 'draft' or 'biometric'"
            return False

        documents = []
        if cbeff_xml:
            cbeff_b64url = base64.urlsafe_b64encode(cbeff_xml.encode("utf-8")).decode("utf-8")
            documents.append({
                "category": "individualBiometrics",
                "value": cbeff_b64url,
            })

        if identity is None:
            from register_id.identity_schema import build_identity

            identity = build_identity(
                uin=uin,
                full_name=full_name,
                date_of_birth=date_of_birth,
                gender=gender,
                email=email,
                phone=phone,
                address_line1=address_line1,
                address_line2=address_line2,
                address_line3=address_line3,
                region=region,
                province=province,
                city=city,
                zone=zone,
                postal_code=postal_code,
                reference_identity_number=reference_identity_number,
            )
        if documents and "individualBiometrics" not in identity:
            # MOSIP IDRepo rejects a document whose category is not also a key of the identity
            # ("validateDocuments failed for individualBiometrics"). This is MOSIP's reference form.
            identity = {
                **identity,
                "individualBiometrics": {
                    "format": "cbeff",
                    "version": 1.0,
                    "value": "individualBiometrics_bio.cbeff",
                },
            }
        request_body: dict[str, Any] = {
            "registrationId": registration_id or self._make_rid(),
            "status": "ACTIVATED",
            "identity": identity,
            "documents": documents,
            "recordStatus": record_status,
        }
        if face_image:
            request_body["faceImage"] = face_image
        if templates is not None:
            request_body["templates"] = templates

        payload = {
            "id": "mosip.id.create",
            "version": "v1",
            "requesttime": self._now_iso(),
            "metadata": {},
            "request": request_body,
        }

        self.last_error = None
        self.last_backend = None
        remote_error = None

        # The registration id is stable for this attempt, so a lost response can be retried.
        r = self._send(
            "POST",
            f"{self.base_url}/idrepository/v1/identity/",
            json_body=payload,
            idempotent=True,
        )
        if r is not None and r.status_code in (200, 201):
            try:
                data = r.json()
            except Exception:
                data = {}
            if not data.get("errors"):
                self.last_status = None
                self.last_backend = "mosip-idrepo-rest"
                return True
            if self._earlier_attempt_saved(data, uin, full_name):
                # A slow first attempt was saved, the client timed out and retried, and the retry
                # got IDR-IDC-012. The UIN is allocated by this server for this attempt, so an
                # existing record with the same UIN and name is this enrolment.
                logger.info("IDRepo already holds this enrolment (IDR-IDC-012 on retry); treating as saved")
                self.last_status = None
                self.last_backend = "mosip-idrepo-rest"
                return True
            remote_error = _enroll_failure_summary(r)
            self.last_status = 502
            logger.warning("IDRepo remote enroll failed: %s", remote_error)
        elif r is None:
            remote_error = f"Failed to connect to MOSIP IDRepo at '{self.base_url}'"
            self.last_status = 503
            logger.warning("IDRepo remote connection failed")
        else:
            remote_error = _enroll_failure_summary(r)
            if self.last_status != 503:
                self.last_status = 502
            logger.warning("IDRepo remote enroll failed: %s", remote_error)

        # 2. In-process fallback
        if self.enable_inprocess_fallback:
            try:
                client = self._get_test_client()
                r = client.post("/idrepository/v1/identity/", json=payload)
                if r.status_code in (200, 201):
                    data = r.json()
                    if not data.get("errors"):
                        self.last_status = None
                        self.last_backend = "inprocess-idrepo"
                        return True
                    errors = data.get("errors", [])
                    err_msgs = [e.get("message", str(e)) for e in errors]
                    self.last_error = f"In-process mock IDRepo error: {', '.join(err_msgs)}"
                    self.last_status = 502
                    return False
            except Exception as e:
                logger.debug(f"In-process IDRepo fallback failed: {e}")

        self.last_error = remote_error or "Unknown error communicating with MOSIP IDRepo"
        return False

    def find_identity(self, uin: str) -> dict[str, Any] | None:
        """The one record for this registration number.

        Spaces are not part of the number. A hyphenated grouping finds the digit
        form of that same number. A record whose own number has different digits
        is not a match.
        """
        compact = re.sub(r"\s+", "", str(uin or ""))
        if not compact:
            return None
        digits = compact.replace("-", "")
        exact = self.get_identity(compact)
        if exact is not None:
            return exact if _record_matches(exact, digits, compact) else None
        if digits == compact or not digits.isdigit():
            return None
        grouped = self.get_identity(digits)
        if grouped is not None and _record_matches(grouped, digits, digits):
            return grouped
        return None

    def get_identity(self, uin: str, include_biometrics: bool = False) -> dict[str, Any] | None:
        """
        Retrieves a citizen identity via GET /idrepository/v1/identity/idvid/{uin} (MOSIP IDRepo 1.2).

        type=demo returns demographics; type=all adds documents (CBEFF) when biometrics are requested.
        Ordinary reads omit face_image and cbeff_xml. Name, email, status, and the login flag stay.
        MOSIP answers HTTP 200 with an `errors` list when the UIN is unknown, so errors mean not found.
        """
        data = self._read_identity(uin, include_biometrics)
        if data is None:
            return None
        return _record_from_read_response(data, uin, include_biometrics)

    def get_details(self, uin: str) -> dict[str, str] | None:
        """
        Every schema field stored for this UIN as plain text, for the citizen's own page.

        No face image, CBEFF, or match vector. None when the UIN is not found.
        """
        from register_id.identity_schema import read_identity

        data = self._read_identity(uin, False)
        if data is None:
            return None
        identity = (data.get("response") or {}).get("identity") or {}
        details = read_identity(identity)
        details.setdefault("UIN", uin)
        return details

    def _read_identity(self, uin: str, include_biometrics: bool) -> dict[str, Any] | None:
        """The GetIdentity envelope, or None when MOSIP does not have this UIN."""
        params = {"type": "all" if include_biometrics else "demo", "idType": "UIN"}
        path = f"/idrepository/v1/identity/idvid/{uin}"

        # 1. Attempt remote HTTP call
        try:
            r = self._send("GET", f"{self.base_url}{path}", params=params)
            if r is not None and r.status_code == 200:
                data = r.json()
                if not data.get("errors") and data.get("response"):
                    return data
        except Exception as e:
            logger.debug(f"IDRepo remote get failed: {e}")

        # 2. In-process fallback
        if self.enable_inprocess_fallback:
            try:
                client = self._get_test_client()
                r = client.get(path, params=params)
                if r.status_code == 200:
                    self.last_status = None
                    return r.json()
            except Exception as e:
                logger.error(f"In-process IDRepo fallback get failed: {e}")

        return None

    def get_face_templates(self, uin: str) -> list[dict[str, Any]]:
        """
        Load match vectors from GET /ida/v1/face-template/uin/{uin}.

        The mock omits embeddings unless this call asks for them. Remote is
        tried first, then the in-process mock. An empty list means the UIN has
        no templates (or both calls failed).
        """
        params = {"includeBiometrics": "true"}
        reached = False
        try:
            r = self._send(
                "GET",
                f"{self.base_url}/ida/v1/face-template/uin/{uin}",
                params=params,
            )
            reached = r is not None
            if r is not None and r.status_code == 200:
                return _templates_from_body(r.json())
        except Exception as e:
            logger.debug(f"IDRepo remote face-template get failed: {e}")

        # A real MOSIP IDRepo has no template endpoint (404). The descriptors are stored in the
        # CBEFF's `others` entries at enrolment, so read the biometric document instead.
        if reached:
            rows = self._templates_from_cbeff(uin)
            if rows:
                return rows

        if self.enable_inprocess_fallback:
            try:
                client = self._get_test_client()
                r = client.get(f"/ida/v1/face-template/uin/{uin}", params=params)
                if r.status_code == 200:
                    self.last_status = None
                    return _templates_from_body(r.json())
            except Exception as e:
                logger.error(f"In-process IDRepo fallback face-template get failed: {e}")

        return []

    def _earlier_attempt_saved(self, data: dict[str, Any], uin: str, full_name: str) -> bool:
        """True when IDRepo refused a create with IDR-IDC-012 because this same enrolment is already stored."""
        errors = data.get("errors") or []
        codes = {err.get("errorCode") for err in errors if isinstance(err, dict)}
        if "IDR-IDC-012" not in codes:
            return False
        existing = self.get_identity(uin)
        return bool(existing) and (existing.get("full_name") or "").strip() == (full_name or "").strip()

    def _templates_from_cbeff(self, uin: str) -> list[dict[str, Any]]:
        """Match vectors from the stored CBEFF (see cbeff.build_cbeff_xml descriptors)."""
        from register_id.cbeff import descriptors_from_cbeff

        record = self.get_identity(uin, include_biometrics=True)
        cbeff_xml = (record or {}).get("cbeff_xml") or ""
        return [
            {"sector": "front", "engine": "face-api-128", "embedding": vector}
            for vector in descriptors_from_cbeff(cbeff_xml)
        ]

    def list_identities(self, limit: int = 50) -> list[dict[str, Any]] | None:
        """
        Recent identities from GET /idrepository/v1/identity/ (the mock's list call).

        Rows keep uin, full_name, email, and created_at. Face bytes and CBEFF
        are never included. None means this IDRepo has no list: the real MOSIP
        IDRepo answers that call with IDR-IDC-003. The caller then lists the
        UINs it enrolled itself.
        """
        try:
            r = self._send(
                "GET",
                f"{self.base_url}/idrepository/v1/identity/",
                params={"limit": limit},
            )
            if r is not None and r.status_code == 200:
                data = r.json()
                rows = data.get("response")
                if isinstance(rows, list) and not data.get("errors"):
                    return [_summary_from_item(item) for item in rows]
        except Exception as e:
            logger.debug(f"IDRepo remote list failed: {e}")

        if self.enable_inprocess_fallback:
            try:
                client = self._get_test_client()
                r = client.get(f"/idrepository/v1/identity/?limit={limit}")
                if r.status_code == 200:
                    self.last_status = None
                    rows = r.json().get("response")
                    if isinstance(rows, list):
                        return [_summary_from_item(item) for item in rows]
            except Exception as e:
                logger.error(f"In-process IDRepo fallback list failed: {e}")

        return None

    def _exchange(self, method: str, path: str, payload: dict | None = None) -> bool:
        """Send one mutating call, then the in-process mock if the remote call fails."""
        self.last_error = None
        self.last_backend = None
        remote_error = None
        url = f"{self.base_url}{path}"
        request_kwargs: dict[str, Any] = {"timeout": _http_timeout(), "headers": self._headers()}
        if payload is not None:
            request_kwargs["json"] = payload

        try:
            response = requests.request(method, url, **request_kwargs)
            if response.status_code in (200, 201):
                data = response.json()
                if not data.get("errors"):
                    self.last_backend = "mosip-idrepo-rest"
                    return True
            remote_error = _failure_message(response)
            logger.warning(f"IDRepo remote {method} {path} failed: {remote_error}")
        except Exception as exc:
            self.last_status = 503
            remote_error = f"Failed to connect to MOSIP IDRepo at '{self.base_url}': {exc}"
            logger.debug(f"IDRepo remote {method} failed: {exc}")

        if self.enable_inprocess_fallback:
            try:
                client = self._get_test_client()
                call = getattr(client, method.lower())
                response = call(path, json=payload) if payload is not None else call(path)
                if response.status_code in (200, 201):
                    data = response.json()
                    if not data.get("errors"):
                        self.last_status = None
                        self.last_backend = "inprocess-idrepo"
                        return True
                self.last_error = f"In-process mock IDRepo error: {_failure_message(response)}"
                return False
            except Exception as exc:
                logger.debug(f"In-process IDRepo fallback {method} failed: {exc}")

        self.last_error = remote_error or "Unknown error communicating with MOSIP IDRepo"
        return False

    def _update_identity(self, uin: str, identity: dict[str, Any], documents: list[dict[str, str]] | None = None) -> bool:
        """
        PATCH /idrepository/v1/identity/ as MOSIP IDRepo 1.2 expects it.

        The UIN goes in request.identity, with a new registration id. Only the
        fields sent are changed; the rest of the record stays as it is.
        """
        from register_id.identity_schema import SCHEMA_VERSION

        # The same values are sent again, so one retry is safe. The local IDRepo once
        # refused a first update with KER-IOV-004 (registrationId) and took the next one.
        for attempt in range(2):
            request_body: dict[str, Any] = {
                "registrationId": self._make_rid(),
                "identity": {"UIN": uin, "IDSchemaVersion": SCHEMA_VERSION, **identity},
            }
            if documents:
                request_body["documents"] = documents
            payload = {
                "id": "mosip.id.update",
                "version": "v1",
                "requesttime": self._now_iso(),
                "metadata": {},
                "request": request_body,
            }
            if self._exchange("PATCH", "/idrepository/v1/identity/", payload):
                return True
            if self.last_status == 503:
                break
        return False

    def update_demographics(self, uin: str, full_name: str, email: str | None = None) -> bool:
        """Correct full name and email for an existing UIN. Does not touch the face."""
        if not full_name or not full_name.strip():
            self.last_error = "full name is required"
            return False
        if self.get_identity(uin) is None:
            self.last_error = "UIN not found"
            return False
        identity: dict[str, Any] = {"fullName": [{"language": "eng", "value": full_name.strip()}]}
        if email and email.strip():
            identity["email"] = email.strip()
        return self._update_identity(uin, identity)

    def delete_face(self, uin: str) -> bool:
        """
        Remove this UIN's face.

        The real IDRepo has no delete for biometrics and refuses a CBEFF with no
        face entry, so the face is replaced by a blank 1x1 image with no match
        vectors. Face checks for this UIN then find nothing to compare.
        """
        from register_id.cbeff import BLANK_FACE_JPEG, build_cbeff_xml

        if self.get_identity(uin) is None:
            self.last_error = "UIN not found"
            return False
        blank = build_cbeff_xml(uin=uin, jpeg_bytes=BLANK_FACE_JPEG, width=1, height=1, descriptors=None)
        document = base64.urlsafe_b64encode(blank.encode("utf-8")).decode("utf-8")
        identity = {"individualBiometrics": {"format": "cbeff", "version": 1.0, "value": "individualBiometrics_bio.cbeff"}}
        return self._update_identity(uin, identity, [{"category": "individualBiometrics", "value": document}])


# Global singleton client
_idrepo_client: IDRepoClient | None = None


def get_idrepo_client() -> IDRepoClient:
    global _idrepo_client
    if _idrepo_client is None:
        _idrepo_client = IDRepoClient(enable_inprocess_fallback=inprocess_fallback_enabled())
    return _idrepo_client
