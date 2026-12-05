"""Step 15: a citizen logs in with UIN + face through Keycloak 16.1.1, with no camera.

Usage: uv run python tools/real-idrepo/15-test-face-login.py .env   (app at :8000, Keycloak at :8080/auth,
face login bound by scripts/keycloak_face_login.py)
1. Enrol a synthetic citizen (synthetic face numbers, as tools/real-idrepo/12-test-portal-api.py).
   Enrol also makes the Keycloak user (username = UIN, attribute uin, no password).
2. Act as the browser opening My ID: Log in -> Keycloak -> face page -> face check -> post the code
   to Keycloak -> Keycloak redeems it at the app -> app callback -> back on /id -> /api/me.
3. Log out and open My ID again: Keycloak must ask for the face again.
4. Give the UIN officer, then admin, in Keycloak. Staff -> Log in -> face -> /staff, and the desk or
   admin API answers. The roles are taken away at the end.
6. The Desk on the real IDRepo: list, correct name and email, login off and on, delete face.
5. As that admin, give a second citizen officer, switch it to admin, and remove it through /api/staff.
   The admin cannot change their own role, and an ID with no login is refused.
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

# 4. Staff are citizens with a role. They log in the same way, from the Staff page.
def staff_login(role):
    s = requests.Session()
    r = s.get(f"{APP}/api/desk/login/start", params={"return_to": "/staff"}, allow_redirects=False, timeout=10)
    r = s.get(r.headers["location"], allow_redirects=False, timeout=10, headers={"Accept": "text/html"})
    face = r.headers.get("location", "")
    step(f"{role}: Staff login goes to the face page", face.startswith(f"{APP}/login/face"), f"HTTP {r.status_code} -> {urlsplit(face).path}")
    fq = parse_qs(urlsplit(face).query)
    ch = s.post(f"{APP}/api/face/challenge", json={"purpose": "check"}, timeout=30).json()["challengeId"]
    v = s.post(f"{APP}/api/login/face", timeout=60, json={
        "uin": uin, "attempt": fq["attempt"][0], "probeDescriptor": near(), "liveness": dict(SWEEP, challengeId=ch)}).json()
    r = s.post(fq["return"][0], data={"loginCode": v.get("loginCode") or "", "uin": uin}, allow_redirects=False, timeout=30,
               headers={"Accept": "text/html"})
    back = r.headers.get("location", "")
    step(f"{role}: Keycloak accepts the face and returns to the staff callback", back.startswith(f"{APP}/api/desk/login/callback"),
         f"HTTP {r.status_code} -> {urlsplit(back).path or r.text[:200]}")
    r = s.get(back, allow_redirects=False, timeout=30, headers={"Accept": "text/html"})
    step(f"{role}: lands on the Staff page", r.headers.get("location") == "/staff", f"-> {r.headers.get('location')}")
    desk = s.get(f"{APP}/api/desk/session", timeout=10)
    step(f"{role}: staff session has the role", desk.ok and desk.json().get("role") == role, f"HTTP {desk.status_code} {desk.text[:120]}")
    return s


def enrol_second():
    """A second citizen, to receive a role from the Admin page."""
    global other_id
    t = api.post(f"{APP}/api/enroll/ticket", timeout=30).json()["ticket"]
    ch = api.post(f"{APP}/api/face/challenge", json={"purpose": "enroll"}, timeout=30).json()["challengeId"]
    n = rng.randint(1000, 9999)
    res = api.post(f"{APP}/api/enroll", headers={"x-enroll-ticket": t}, timeout=120, json={
        "fullName": f"Second Officer {n}", "email": f"second{n}@example.org",
        "gender": "Male", "dateOfBirth": "1990-01-01", "phone": "9876543210",
        "addressLine1": "Line 1", "addressLine2": "Line 2", "addressLine3": "Line 3",
        "region": "Region", "province": "Province", "city": "City", "zone": "Zone", "postalCode": "10200",
        "referenceIdentityNumber": f"{rng.randint(10**9, 10**10 - 1)}",
        "faceImage": JPEG, "faceDescriptors": [second_face] * 3,
        "liveness": dict(SWEEP, challengeId=ch),
        "consent": {"accepted": True, "purpose": "Create a citizen ID and store the face image for this registration",
                    "acceptedAt": time.time(), "language": "eng"}})
    step("enrol a second citizen", res.status_code == 200 and res.json().get("loginReady") is True, f"HTTP {res.status_code}")
    second = res.json()["uin"]
    found = requests.get(f"{KC}/admin/realms/mosip/users", headers=H, timeout=10, params={"username": second, "exact": "true"}).json()
    other_id = found[0]["id"]
    print("    second UIN:", second)
    return second


other_id = None
second_face = [round(rng.uniform(-0.2, 0.2), 6) for _ in range(128)]


def face_code(who, probe):
    """Ask the face-login check for a code, as the face page does."""
    ch = requests.post(f"{APP}/api/face/challenge", json={"purpose": "check"}, timeout=30).json()["challengeId"]
    return requests.post(f"{APP}/api/login/face", timeout=60, json={
        "uin": who, "attempt": "step15-desk-check-" + "0" * 20, "probeDescriptor": probe,
        "liveness": dict(SWEEP, challengeId=ch)}).json()


mosip_roles = {r["name"]: r for r in requests.get(f"{KC}/admin/realms/mosip/roles", headers=H, timeout=10).json()}
role_url = f"{KC}/admin/realms/mosip/users/{users[0]['id']}/role-mappings/realm"
try:
    requests.post(role_url, headers=H, json=[mosip_roles["officer"]], timeout=10)
    officer = staff_login("officer")
    r = officer.get(f"{APP}/api/citizens", timeout=30)
    step("officer: desk list answers", r.status_code == 200, f"HTTP {r.status_code}")
    r = officer.get(f"{APP}/api/checks", timeout=30)
    step("officer: admin-only list is refused", r.status_code == 403, f"HTTP {r.status_code}")
    requests.delete(role_url, headers=H, json=[mosip_roles["officer"]], timeout=10)
    requests.post(role_url, headers=H, json=[mosip_roles["admin"]], timeout=10)
    admin = staff_login("admin")
    r = admin.get(f"{APP}/api/checks", timeout=30)
    step("admin: admin list answers", r.status_code == 200, f"HTTP {r.status_code}")

    # 5. The Admin page gives and takes roles by ID number, through the app's own Keycloak account.
    other_uin = enrol_second()
    why = {"reason": "Desk officer for the step 15 check"}
    r = admin.post(f"{APP}/api/staff", json={"uin": other_uin, "role": "officer", **why}, timeout=30)
    step("admin gives a second ID the officer role", r.status_code == 200, f"HTTP {r.status_code} {r.text[:160]}")
    listed = {row["uin"]: row["role"] for row in admin.get(f"{APP}/api/staff", timeout=60).json()}
    step("the staff list shows both", listed.get(other_uin) == "officer" and listed.get(uin) == "admin", f"{len(listed)} staff")
    r = admin.post(f"{APP}/api/staff/{other_uin}/role", json={"role": "admin", **why}, timeout=30)
    held = {x["name"] for x in requests.get(f"{KC}/admin/realms/mosip/users/{other_id}/role-mappings/realm", headers=H, timeout=10).json()}
    step("Save role switches officer to admin in Keycloak", r.status_code == 200 and "admin" in held and "officer" not in held,
         f"HTTP {r.status_code} roles={sorted(held & {'officer', 'admin'})}")
    r = officer.post(f"{APP}/api/citizens/{other_uin}/login-disabled", timeout=30,
                     json={"disabled": True, "reason": "Disable login after a desk review"})
    step("an officer cannot turn off an admin's login", r.status_code == 403, f"HTTP {r.status_code}")
    r = admin.request("DELETE", f"{APP}/api/staff/{other_uin}", json=why, timeout=30)
    held = {x["name"] for x in requests.get(f"{KC}/admin/realms/mosip/users/{other_id}/role-mappings/realm", headers=H, timeout=10).json()}
    step("Remove takes both roles away", r.status_code == 200 and not held & {"officer", "admin"}, f"HTTP {r.status_code}")
    r = admin.request("DELETE", f"{APP}/api/staff/{uin}", json=why, timeout=30)
    step("an admin cannot remove their own role", r.status_code == 409, f"HTTP {r.status_code}")
    r = admin.post(f"{APP}/api/staff", json={"uin": "1000000001", "role": "officer", **why}, timeout=30)
    step("an ID with no login is refused", r.status_code == 404, f"HTTP {r.status_code}")

    # 6. The Desk on the real IDRepo (FINDINGS bugs 6-8), on the second citizen.
    r = admin.get(f"{APP}/api/citizens", timeout=120)
    step("Desk list shows the new citizen", r.status_code == 200 and any(row["uin"] == other_uin for row in r.json()),
         f"HTTP {r.status_code} rows={len(r.json()) if r.ok else '-'}")
    r = admin.post(f"{APP}/api/citizens/{other_uin}/demographics", timeout=60, json={
        "fullName": "Second Officer Corrected", "email": "corrected@example.org", "reason": "Correct a misspelled legal name"})
    person = admin.get(f"{APP}/api/citizens/{other_uin}", timeout=30).json()
    step("Save corrects the name and email in the real IDRepo", r.status_code == 200
         and person.get("fullName") == "Second Officer Corrected" and person.get("email") == "corrected@example.org",
         f"HTTP {r.status_code} name={person.get('fullName')}")
    v = face_code(other_uin, second_face)
    step("the corrected citizen still logs in with the face", bool(v.get("loginCode")), f"match={v.get('isFaceMatch')}")
    r = admin.post(f"{APP}/api/citizens/{other_uin}/login-disabled", timeout=30,
                   json={"disabled": True, "reason": "Disable login after a desk review"})
    person = admin.get(f"{APP}/api/citizens/{other_uin}", timeout=30).json()
    v = face_code(other_uin, second_face)
    step("Login off: the Desk shows it and the face gets no code", r.status_code == 200
         and person.get("loginDisabled") is True and not v.get("loginCode"), f"HTTP {r.status_code} code={'yes' if v.get('loginCode') else 'no'}")
    r = admin.post(f"{APP}/api/citizens/{other_uin}/login-disabled", timeout=30,
                   json={"disabled": False, "reason": "Turn login back on after review"})
    v = face_code(other_uin, second_face)
    step("Login on again: the face gets a code", r.status_code == 200 and bool(v.get("loginCode")), f"HTTP {r.status_code}")
    r = admin.post(f"{APP}/api/citizens/{uin}/login-disabled", timeout=30,
                   json={"disabled": True, "reason": "Disable login after a desk review"})
    step("an admin cannot turn off their own login", r.status_code == 409, f"HTTP {r.status_code}")
    r = admin.post(f"{APP}/api/citizens/{other_uin}/delete-face", timeout=60,
                   json={"reason": "Remove a face that is no longer valid"})
    v = face_code(other_uin, second_face)
    details = admin.get(f"{APP}/api/citizens/{other_uin}", timeout=30).json()
    step("Delete face: the same face no longer matches, the record stays", r.status_code == 200
         and "isFaceMatch" in v and not v["isFaceMatch"] and not v.get("loginCode")
         and details.get("fullName") == "Second Officer Corrected",
         f"HTTP {r.status_code} match={v.get('isFaceMatch')}")
finally:
    requests.delete(role_url, headers=H, json=[mosip_roles["officer"], mosip_roles["admin"]], timeout=10)
    if other_id:
        requests.delete(f"{KC}/admin/realms/mosip/users/{other_id}/role-mappings/realm", headers=H,
                        json=[mosip_roles["officer"], mosip_roles["admin"]], timeout=10)
print("DONE. Test UIN", uin)
