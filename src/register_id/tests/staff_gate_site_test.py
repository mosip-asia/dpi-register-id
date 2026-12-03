"""Live staff-gate checks against a running register-id site.

Skipped during unit runs. Point the variables at the process under test:

    REGISTER_ID_SITE=http://127.0.0.1:8000
    REGISTER_ID_WEB=http://127.0.0.1:5173

The site variable is the API. The web variable is the portal that serves the
current bundle. The Vite dev server is that portal while the built files in
web/dist are still the previous release.
"""

from __future__ import annotations

import os
import subprocess
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

import pytest

SITE = os.environ.get("REGISTER_ID_SITE", "").rstrip("/")
WEB = os.environ.get("REGISTER_ID_WEB", "").rstrip("/")
ROOT = Path(__file__).resolve().parents[3]

pytestmark = pytest.mark.skipif(not SITE, reason="REGISTER_ID_SITE is not set")


class _NoRedirect(urllib.request.HTTPErrorProcessor):
    def http_response(self, request, response):
        return response

    https_response = http_response


_OPENER = urllib.request.build_opener(_NoRedirect)


def _exchange(method: str, path: str) -> tuple[int, str, str, dict[str, str]]:
    request = urllib.request.Request(SITE + path, method=method)
    try:
        with _OPENER.open(request, timeout=10) as response:
            status = response.status
            location = response.headers.get("Location", "")
            folded: dict[str, str] = {}
            for key, value in response.headers.items():
                folded[key.lower()] = folded.get(key.lower(), "") + value
            payload = response.read().decode("utf-8", "replace")
    except urllib.error.URLError as exc:
        pytest.fail(f"{method} {path} failed: {exc}")
    return status, location, payload, folded


def _request(method: str, path: str) -> tuple[int, str, str]:
    status, location, payload, _headers = _exchange(method, path)
    return status, location, payload


def test_staff_pages_are_served_as_the_portal_shell():
    for path in ("/staff", "/desk", "/admin", "/staff?notice=role"):
        status, _location, payload = _request("GET", path)
        assert status == 200, path
        assert "register-id" in payload, path
        assert '"detail"' not in payload[:80]


def test_desk_session_without_a_cookie_is_unauthorized():
    status, _location, payload = _request("GET", "/api/desk/session")
    assert status == 401
    assert "access_token" not in payload
    assert "eyJ" not in payload


def test_staff_login_start_stays_on_keycloak():
    status, location, _payload = _request("GET", "/api/desk/login/start")
    parsed = urlparse(location)
    assert status == 302
    assert parsed.scheme in {"http", "https"}
    assert parsed.netloc != urlparse(SITE).netloc
    assert parsed.path.endswith("/protocol/openid-connect/auth")
    assert "code_challenge=" in (parsed.query or "")


def test_unsafe_staff_return_is_not_an_open_redirect():
    status, location, _payload = _request(
        "GET",
        "/api/desk/login/start?return_to=https://evil.example/phish",
    )
    assert status == 302
    assert "evil.example" not in location
    assert urlparse(location).path.endswith("/protocol/openid-connect/auth")


def test_logout_without_a_session_returns_to_staff():
    status, _location, payload, headers = _exchange("POST", "/api/desk/logout")
    assert status == 200
    assert "logged_out" in payload
    assert "/staff" in headers.get("set-cookie", "")


@pytest.mark.skipif(not WEB, reason="REGISTER_ID_WEB is not set")
def test_portal_staff_entry_in_the_browser():
    script = ROOT / "scripts" / "staff-gate-browser.mjs"
    completed = subprocess.run(
        ["node", str(script)],
        check=False,
        text=True,
        capture_output=True,
        env={**os.environ, "REGISTER_ID_WEB": WEB},
        timeout=60,
    )
    assert completed.returncode == 0, completed.stdout + completed.stderr
