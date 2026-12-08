#!/usr/bin/env python3
"""Idempotent Keymanager master key initialization (ROOT, KERNEL, ID_REPO)."""

from __future__ import annotations

import datetime
import os
import sys

import requests


def _now() -> str:
    t = datetime.datetime.now(datetime.timezone.utc)
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond // 1000:03d}Z"


def main() -> int:
    kc_base = os.environ["KEYCLOAK_INTERNAL_URL"].rstrip("/")
    realm = os.environ.get("KEYCLOAK_REALM", "mosip").strip() or "mosip"
    secret = os.environ["IDREPO_AUTH_SECRET"]
    km_base = os.environ.get("KEYMANAGER_URL", "http://keymanager:8088").rstrip("/")

    tok_resp = requests.post(
        f"{kc_base}/realms/{realm}/protocol/openid-connect/token",
        data={
            "grant_type": "client_credentials",
            "client_id": "mosip-idrepo-client",
            "client_secret": secret,
        },
        timeout=15,
    )
    if tok_resp.status_code != 200:
        print(f"Keycloak token request failed: HTTP {tok_resp.status_code}", file=sys.stderr)
        return 1
    token = tok_resp.json()["access_token"]

    ok = True
    for app_id in ("ROOT", "KERNEL", "ID_REPO"):
        body = {
            "id": "string",
            "version": "1.0",
            "requesttime": _now(),
            "metadata": {},
            "request": {
                "applicationId": app_id,
                "referenceId": "",
                "force": False,
                "commonName": f"Local {app_id}",
                "organizationUnit": "register-id local",
                "organization": "local",
                "location": "local",
                "state": "local",
                "country": "TH",
            },
        }
        r = requests.post(
            f"{km_base}/v1/keymanager/generateMasterKey/CERTIFICATE",
            json=body,
            cookies={"Authorization": token},
            timeout=60,
        )
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        errors = data.get("errors") or []
        status = (data.get("response") or {}).get("status")
        if r.ok and not errors:
            print(f"{app_id}: {status or 'key ready'}")
        else:
            ok = False
            print(f"{app_id}: HTTP {r.status_code} {errors[:1] or r.text[:200]}", file=sys.stderr)
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
