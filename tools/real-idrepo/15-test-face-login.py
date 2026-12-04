"""Step 15: a citizen logs in with UIN + face through Keycloak 16.1.1, with no camera.

Usage: uv run python tools/real-idrepo/15-test-face-login.py .env   (app at :8000, Keycloak at :8080/auth,
face login bound by scripts/keycloak_face_login.py)
1. Enrol a synthetic citizen (synthetic face numbers, as tools/real-idrepo/12-test-portal-api.py).
   Enrol also makes the Keycloak user (username = UIN, attribute uin, no password).
2. Act as the browser opening My ID: Log in -> Keycloak -> face page -> face check -> post the code
   to Keycloak -> Keycloak redeems it at the app -> app callback -> back on /id -> /api/me.
3. Log out and open My ID again: Keycloak must ask for the face again.
Prints status lines only, never codes, cookies or secrets.
"""
import random
import sys
import time
from urllib.parse import parse_qs, urljoin, urlsplit

import requests
from dotenv import dotenv_values

APP = "http://localhost:8000"
KC = "http://localhost:8080/auth"
JPEG = "data:image/jpeg;base64,/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8QEBEQCgwSExIQEw8QEBD/yQALCAABAAEBAREA/8wABgAQEAX/2gAIAQEAAD8A0s8g/9k="
SWEEP = {"engine": "face-api-128", "blinkCount": 0, "sweepYaws": [-0.5, -0.25, 0.0, 0.25, 0.5]}

env = dotenv_values(sys.argv[1])
rng = random.Random()
base = [rng.uniform(-0.2, 0.2) for _ in range(128)]


def near(spread=0.01):
    return [round(v + rng.uniform(-spread, spread), 6) for v in base]


def step(name, ok, extra=""):
    print(("OK  " if ok else "FAIL"), name, extra)
    if not ok:
        sys.exit(1)


# 1. Enrol
api = requests.Session()
ticket = api.post(f"{APP}/api/enroll/ticket", timeout=30).json()["ticket"]
challenge = api.post(f"{APP}/api/face/challenge", json={"purpose": "enroll"}, timeout=30).json()["challengeId"]
tag = rng.randint(1000, 9999)
r = api.post(f"{APP}/api/enroll", headers={"x-enroll-ticket": ticket}, timeout=120, json={
    "fullName": f"Face Login Test {tag}", "email": f"face.login{tag}@example.org",
    "gender": "Female", "dateOfBirth": "1994-04-04", "phone": "9876543210",
    "addressLine1": "Line 1", "addressLine2": "Line 2", "addressLine3": "Line 3",
    "region": "Region", "province": "Province", "city": "City", "zone": "Zone", "postalCode": "10200",
    "referenceIdentityNumber": f"{rng.randint(10**9, 10**10 - 1)}",
    "faceImage": JPEG, "faceDescriptors": [near() for _ in range(3)],
    "liveness": dict(SWEEP, challengeId=challenge),
    "consent": {"accepted": True, "purpose": "Create a citizen ID and store the face image for this registration",
                "acceptedAt": time.time(), "language": "eng"}})
step("enrol", r.status_code == 200, f"HTTP {r.status_code}")
uin = r.json()["uin"]
print("    test UIN:", uin)
step("enrol made the Keycloak user", r.json().get("loginReady") is True, f"loginReady={r.json().get('loginReady')}")
tok = requests.post(f"{KC}/realms/master/protocol/openid-connect/token", timeout=10, data={
    "grant_type": "password", "client_id": "admin-cli",
    "username": env["KEYCLOAK_ADMIN_USER"], "password": env["KEYCLOAK_ADMIN_PASSWORD"]}).json()["access_token"]
H = {"Authorization": f"Bearer {tok}"}
users = requests.get(f"{KC}/admin/realms/mosip/users", headers=H, timeout=10, params={"username": uin, "exact": "true"}).json()
creds = requests.get(f"{KC}/admin/realms/mosip/users/{users[0]['id']}/credentials", headers=H, timeout=10).json() if users else None
step("Keycloak user has the UIN and no password", len(users) == 1 and users[0].get("attributes", {}).get("uin") == [uin] and creds == [],
     f"users={len(users)} credentials={len(creds or [])}")

# 2. Browser opens My ID
b = requests.Session()
r = b.get(f"{APP}/api/me", timeout=10)
step("My ID without login is refused", r.status_code == 401, f"HTTP {r.status_code}")
r = b.get(f"{APP}/api/login/start", params={"return": "/id"}, allow_redirects=False, timeout=10)
kc_auth = r.headers.get("location", "")
step("app sends to Keycloak and asks for a fresh login", r.status_code in (302, 303, 307) and "/auth/realms/mosip/" in kc_auth
     and parse_qs(urlsplit(kc_auth).query).get("prompt") == ["login"], f"HTTP {r.status_code}")
r = b.get(r.headers["location"], allow_redirects=False, timeout=10, headers={"Accept": "text/html"})
loc = r.headers.get("location", "")
step("Keycloak sends to face page", r.status_code in (302, 303) and loc.startswith(f"{APP}/login/face"),
     f"HTTP {r.status_code} -> {urlsplit(loc).path or r.text[:200]}")
q = parse_qs(urlsplit(loc).query)
attempt, return_to = q["attempt"][0], q["return"][0]
r = b.get(loc, timeout=10)
step("face page loads", r.status_code == 200, f"HTTP {r.status_code}")
r = b.get(f"{APP}/api/login/face/target", params={"return": return_to}, timeout=10)
step("return address accepted", r.status_code == 200, f"HTTP {r.status_code}")
challenge = b.post(f"{APP}/api/face/challenge", json={"purpose": "check"}, timeout=30).json()["challengeId"]
r = b.post(f"{APP}/api/login/face", timeout=60, json={
    "uin": uin, "attempt": attempt, "probeDescriptor": near(), "liveness": dict(SWEEP, challengeId=challenge)})
verdict = r.json()
step("face matches and a login code is given", r.status_code == 200 and verdict.get("isFaceMatch") and bool(verdict.get("loginCode")),
     f"HTTP {r.status_code} match={verdict.get('isFaceMatch')} code={'yes' if verdict.get('loginCode') else 'no'} {verdict.get('message') or verdict.get('detail') or ''}")
r = b.post(return_to, data={"loginCode": verdict["loginCode"], "uin": uin}, allow_redirects=False, timeout=30,
           headers={"Accept": "text/html"})
loc = r.headers.get("location", "")
step("Keycloak accepts the code and sends back to the app", r.status_code in (302, 303) and loc.startswith(f"{APP}/api/login/callback"),
     f"HTTP {r.status_code} -> {urlsplit(loc).path or r.text[:300]}")
r = b.get(loc, allow_redirects=False, timeout=30, headers={"Accept": "text/html"})
step("app callback sets the session and returns to My ID", r.status_code in (302, 303) and r.headers.get("location") == "/id",
     f"HTTP {r.status_code} -> {r.headers.get('location', '')}")
r = b.get(f"{APP}/api/login/session", timeout=10)
step("signed in as the citizen", r.status_code == 200 and r.json().get("uin") == uin,
     f"HTTP {r.status_code} uin={r.json().get('uin') if r.ok else '-'}")
r = b.get(f"{APP}/api/me", params={"uin": "1111111111"}, timeout=30)
me = r.json() if r.ok else {}
details = me.get("details") or {}
step("My ID shows this citizen's own record", r.status_code == 200 and me.get("uin") == uin
     and details.get("fullName") == f"Face Login Test {tag}" and details.get("city") == "City",
     f"HTTP {r.status_code} fields={sorted(details)}")

# 3. Log out, open My ID again: the face must be asked again (shared machines).
b.post(f"{APP}/api/login/logout", timeout=10)
r = b.get(f"{APP}/api/me", timeout=10)
step("after Log out My ID is refused", r.status_code == 401, f"HTTP {r.status_code}")
r = b.get(f"{APP}/api/login/start", params={"return": "/id"}, allow_redirects=False, timeout=10)
r = b.get(r.headers["location"], allow_redirects=False, timeout=10, headers={"Accept": "text/html"})
again = r.headers.get("location", "")
step("Keycloak asks for the face again", again.startswith(f"{APP}/login/face"), f"HTTP {r.status_code} -> {urlsplit(again).path}")

# A face far from the enrolled one must not get a code.
challenge = b.post(f"{APP}/api/face/challenge", json={"purpose": "check"}, timeout=30).json()["challengeId"]
other = [rng.uniform(-0.2, 0.2) for _ in range(128)]
r = b.post(f"{APP}/api/login/face", timeout=60, json={
    "uin": uin, "attempt": attempt, "probeDescriptor": other, "liveness": dict(SWEEP, challengeId=challenge)})
step("a different face gets no code", r.status_code == 200 and not r.json().get("loginCode"),
     f"match={r.json().get('isFaceMatch')}")
print("DONE. Test UIN", uin)
