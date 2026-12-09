# The sandbox-kit patch, change by change

This page explains every change in [sandbox-kit-face-login.patch](sandbox-kit-face-login.patch): what each one does and why it is needed. How to apply the patch: [sandbox-kit-face-login-changes.md](sandbox-kit-face-login-changes.md).

## Words used on this page

| Word | Meaning |
|---|---|
| Kit | The Sandbox Kit, repository `mosip-asia/sandbox-kit`. Its script installs register-id. |
| Realm | A separate space in Keycloak, with its own users, roles and login pages. MOSIP uses realm `mosip`. register-id now uses realm `register-id`. |
| Client | An app registered in Keycloak. Keycloak only works with registered apps. register-id has 3 clients, one per job. |
| Role | A permission given to a user, for example `officer` or `admin`. |
| Secret | A password one program uses to prove itself to another. The Kit keeps the app's secrets in a Kubernetes Secret named `register-id`. |
| Mark | A label the Kit writes on what it creates (`sandbox-kit.mosip.io/app` = the environment). It shows "the Kit made this". |

register-id's 3 clients:

| Client | Job | Realm |
|---|---|---|
| `register-id` | Logs people in (My ID and Staff). | `register-id` |
| `register-id-admin` | Creates login accounts at enrolment, and gives roles. | `register-id` |
| `register-id-idrepo` | Saves and reads people in MOSIP ID Repo. | `mosip`, because ID Repo accepts only tokens from realm `mosip`. |

## Why the Kit needs a patch at all

The Kit installs register-id with its own script, `scripts/diagnostics/app_register_id.py`. That script was written for the old register-id, which used realm `mosip` for everything. register-id v0.1.0 needs three new things:

1. Its own realm, `register-id`, for people's login accounts.
2. Face login: a secret shared by Keycloak and register-id, and a camera script on Keycloak's login page.
3. Staff login: a second return address, `/api/desk/login/callback`.

Without the patch, v0.1.0 does not start (its secret is missing), and login would go to the wrong realm.

---

## File 1. `scripts/diagnostics/app_register_id.py`: the deploy script

### 1.1 The description at the top

```diff
-  * three clients in the `mosip` realm ...
+  * a realm of its own, `register-id` ... with the realm roles `officer` and `admin`; in it, a public PKCE login client with a `uin` claim and a service client ...
+  * one client in the `mosip` realm ... an identity client ...
```

- **What:** a comment that lists what the script creates.
- **Why:** it must match the new code: 1 realm with 2 clients, plus 1 client in `mosip`.

### 1.2 The new realm's name and its roles

```diff
+APP_REALM = 'register-id'
+APP_ROLES = ('officer', 'admin')
```

- **What:** names the new realm, and the 2 roles the app gives to staff.
- **Why:** the script only knew `REALM = 'mosip'`. Now it needs a second name to say "the app's realm".
- **The roles:** `officer` lets a person work at the Desk. `admin` also lets them give roles to others. They must exist in the realm before anyone can be given them.

### 1.3 Which clients go in the new realm

```diff
+APP_CLIENTS = (LOGIN_CLIENT, ADMIN_CLIENT)
```

- **What:** the list of clients that live in realm `register-id`: the login client and the admin client.
- **Why:** the 3 clients now live in 2 realms. With this list, the script knows where to create, check and delete each one. A client not on the list (`register-id-idrepo`) stays in `mosip`.

### 1.4 The face secret is added to the app's secrets

```diff
-SECRET_KEYS = (... 'EMAIL_PASSWORD', 'SMTP_PASSWORD')
+SECRET_KEYS = (... 'EMAIL_PASSWORD', 'SMTP_PASSWORD', 'FACE_LOGIN_REDEEM_SECRET')
```

- **What:** `SECRET_KEYS` lists the secrets the script stores for the app. `FACE_LOGIN_REDEEM_SECRET` is added.
- **Why:** Keycloak and register-id need this shared secret for face login. Without it, the v0.1.0 app doesn't start.

### 1.5 The app's Keycloak settings

```diff
-'keycloak': {..., 'realm': REALM, ...}
+'keycloak': {..., 'realm': APP_REALM, 'idrepoRealm': REALM, ...}
```

- **What:** the settings the app receives:
  - `realm` = `register-id`: log people in here.
  - `idrepoRealm` = `mosip`: get the token for MOSIP ID Repo here.
- **Why:** before, the app used `mosip` for both. Now login and MOSIP are in different realms, so the app needs both names.

### 1.6 The face secret is made once and kept

```diff
-for key in ('DJANGO_SECRET_KEY', ..., 'REGISTER_ID_OPERATOR_TOKEN'):
+for key in ('DJANGO_SECRET_KEY', ..., 'REGISTER_ID_OPERATOR_TOKEN', 'FACE_LOGIN_REDEEM_SECRET'):
     result[key] = kept.get(key) or random_source.token_urlsafe(48)
```

- **What:** FACE_LOGIN_REDEEM_SECRET is added to the list of secrets the deploy reuses: it keeps the saved value, and makes a new one only on the first deploy.
- **Why:** So the face secret stays the same password on every deploy. Keycloak has a copy of it, pasted in once by hand, and the two copies must always match. Without this change the secret could change on a redeploy, Keycloak's copy would no longer match, and face login would break.

### 1.7 `call()` can work in any realm (the main change)

```diff
-def call(self, method, path, document=None, expected=(200,)):
-    ... '/admin/realms/%s%s' % (REALM, path) ...
+def call(self, method, path, document=None, expected=(200,), realm=REALM):
+    where = '/admin/realms' + ('/' + realm if realm else '') + path
```

- **What:** `call()` sends every request from the script to Keycloak. It now takes a `realm`. When none is given, it uses `mosip`, as before.
- **Why:** before, every request went to realm `mosip`, with no way to choose. This is why the script could not use another realm.
- `realm=''` means "the list of all realms". The script uses it once, to create the new realm.
- Old code that gives no realm still works in `mosip`, unchanged.

### 1.8 `client()`, `owned()` and `ensure()` take a realm too

```diff
-def client(self, client_id):
+def client(self, client_id, realm=REALM):
-def owned(self, client_id, environment):
+def owned(self, client_id, environment, realm=REALM):
-def ensure(self, client_id, environment, settings):
+def ensure(self, client_id, environment, settings, realm=REALM):
```

- **What:** three helpers that use `call()`:
  - `client()` finds a client by name.
  - `owned()` checks that a client carries the Kit's mark.
  - `ensure()` creates a client, or updates it if it exists.

  Each now takes a realm and passes it on to `call()`.
- **Why:** so they can find, check and create clients in realm `register-id`, not only in `mosip`.

### 1.9 A new safety check: `check_owned()`

```diff
+def check_owned(self, environment):
+    realm = self.call('GET', '', expected=(200, 404), realm=APP_REALM)
+    if realm is not None:
+        if (realm.get('attributes') or {}).get(LABEL_OWNER) != environment:
+            raise Refused('keycloak_realm_exists_and_is_not_ours')
+        for name in APP_CLIENTS:
+            self.owned(name, environment, APP_REALM)
+    self.owned(IDREPO_CLIENT, environment)
+    return realm is not None
```

- **What:** runs before the script changes anything. In order:
  1. Does realm `register-id` exist? (404 means no.)
  2. If yes: does it carry this environment's mark? If not, stop with `keycloak_realm_exists_and_is_not_ours`.
  3. If yes: do the 2 app clients in it carry the mark? If not, stop.
  4. Does the ID Repo client in `mosip` carry the mark? If not, stop.
- **Why:** the script must never change a realm or client that a person or another environment made. The old check looked at 3 clients in `mosip` only. Now it looks in the right realm for each one.

### 1.10 A new step: `ensure_realm()` creates the realm and roles

```diff
+def ensure_realm(self, environment, frontend_url):
+    realm = self.call('GET', '', expected=(200, 404), realm=APP_REALM)
+    if realm is None:
+        self.call('POST', '', {'realm': APP_REALM, 'displayName': 'Register ID', 'enabled': True, 'sslRequired': 'external',
+                               'registrationAllowed': False, 'loginWithEmailAllowed': True, 'duplicateEmailsAllowed': False,
+                               'attributes': {LABEL_OWNER: environment, 'frontendUrl': frontend_url}}, expected=(201,), realm='')
+    else:
+        attributes = realm.get('attributes') or {}
+        if attributes.get(LABEL_OWNER) != environment:
+            raise Refused('keycloak_realm_exists_and_is_not_ours')
+        if attributes.get('frontendUrl') != frontend_url:
+            self.call('PUT', '', {'realm': APP_REALM, 'attributes': dict(attributes, frontendUrl=frontend_url)}, expected=(204,), realm=APP_REALM)
+    for role in APP_ROLES:
+        if self.call('GET', '/roles/' + role, expected=(200, 404), realm=APP_REALM) is None:
+            self.call('POST', '/roles', {'name': role}, expected=(201,), realm=APP_REALM)
```

- **What:**
  - First deploy: creates realm `register-id`, with the Kit's mark.
  - Later deploys: the realm exists, so nothing is created. If its Frontend URL is missing or wrong, it is set, and every other attribute, the Kit's mark included, is kept.
  - Each deploy: adds the role `officer` or `admin` if it is missing.
- **The realm's settings:**

  | Setting | Meaning |
  |---|---|
  | `enabled: True` | The realm is on. |
  | `sslRequired: 'external'` | Requests from outside must use HTTPS. |
  | `registrationAllowed: False` | Nobody can sign up on Keycloak's page. Accounts come only from enrolment in register-id. |
  | `loginWithEmailAllowed: True` | People may type their email instead of their UIN. |
  | `duplicateEmailsAllowed: False` | Two accounts cannot share one email. |
  | `attributes: {LABEL_OWNER: environment}` | The Kit's mark. |
  | `attributes: {frontendUrl: 'https://iam.<domain>/auth'}` | Keycloak's public address. Keycloak writes it into its login pages and tokens, whatever address a request came in on. The Kit sets the same on realm `mosip`. Without it, Keycloak could build `http://` links when it is reached through a proxy, and browsers would block the login form. |

- **Why:** the realm did not exist before. Now the deploy makes it, so nobody creates it by hand.

### 1.11 `ensure_clients()`: each client in its realm

This step sets up the 3 clients on every deploy.

**a) Check first, then make the realm:**

```diff
-for name in CLIENTS:
-    self.owned(name, environment)
+self.check_owned(environment)
+self.ensure_realm(environment, 'https://iam.%s/auth' % domain)
```

- **Why:** run the safety check (1.9) before any change, then make sure the realm exists (1.10), because the next clients go in it.

**b) The login client goes in realm `register-id`, with the staff address:**

```diff
-'redirectUris': [origin + '/api/login/callback'], ...})
+'redirectUris': [origin + '/api/login/callback', origin + '/api/desk/login/callback'], ...}, APP_REALM)
```

- **What:** the login client is now in `register-id`, and has a second return address.
- **Why:** after login, Keycloak sends a person back only to an address on this list.
  - `/api/login/callback`: My ID.
  - `/api/desk/login/callback`: Staff (new).

  Without the second address, staff login fails with Keycloak's error "Invalid parameter: redirect_uri".

**c) The `uin` mapper (new):**

```diff
+uin = {'name': 'uin', 'protocol': 'openid-connect', 'protocolMapper': 'oidc-usermodel-attribute-mapper',
+       'config': {'user.attribute': 'uin', 'claim.name': 'uin', ...}}
+if not any(row.get('name') == uin['name'] for row in self.call('GET', '/clients/%s/protocol-mappers/models' % login, realm=APP_REALM) or []):
+    self.call('POST', '/clients/%s/protocol-mappers/models' % login, uin, expected=(201,), realm=APP_REALM)
```

- **What:** adds a mapper that copies the user's `uin` into the login token. Only if it is not there yet.
- **Why:** after login, register-id reads the UIN from the token to know who logged in. Before, this was a manual step in the Keycloak console.

**d) The admin client goes in realm `register-id`, with that realm's permissions:**

```diff
-administration = self.ensure(ADMIN_CLIENT, environment, dict(service, secret=admin_secret))
-management = self.client('realm-management')
+administration = self.ensure(ADMIN_CLIENT, environment, dict(service, secret=admin_secret), APP_REALM)
+management = self.client('realm-management', APP_REALM)
 ... (the next three calls also get realm=APP_REALM)
```

- **What:** the admin client gets `manage-users` and `view-users` in realm `register-id`.
- **Why:** it creates people's accounts and gives roles. Those accounts are now in `register-id`, so its permissions must be in that realm.

**e) The ID Repo client: no change.** It stays in `mosip`, with its roles and its audience mapper, as before.

### 1.12 `remove_clients()`: delete in the right realms, keep the realm

```diff
-rows = [self.owned(name, environment) for name in CLIENTS]
+app_realm = self.check_owned(environment)
+rows = [(self.owned(name, environment, APP_REALM) if app_realm else None, APP_REALM) for name in APP_CLIENTS]
+rows.append((self.owned(IDREPO_CLIENT, environment), REALM))
 ...
-        self.call('DELETE', '/clients/' + row['id'], expected=(204,))
+        self.call('DELETE', '/clients/' + row['id'], expected=(204,), realm=realm)
```

- **What:** used when the Kit uninstalls register-id. It deletes the 2 app clients from `register-id` and the ID Repo client from `mosip`. It does not delete the realm.
- **Why:**
  - The old code looked for all 3 clients in `mosip` and would miss the 2 in `register-id`.
  - The realm holds every person's login account. Keeping it keeps the accounts, and a later deploy uses it again.

### 1.13 `deploy`, `remove` and `check` use the new safety check

```diff
-for name in CLIENTS:
-    keycloak.owned(name, environment)
+keycloak.check_owned(environment)
```

- **What:** the same change in 3 places: `deploy()`, `remove()`, and the `check` operation in `main()`.
- **Why:** all three now refuse the same things, in the right realms, before anything changes. `check` changes nothing, so running it before `deploy` shows a problem early.

---

## File 2. `chart/templates/deployment.yaml`: how the app is started

The Kit keeps its own copy of register-id's Helm chart, the recipe for running the app. The patch copies in the v0.1.0 version, unchanged.

### 2.1 The ID Repo realm

```diff
+{{- if .Values.keycloak.idrepoRealm }}
+- name: IDREPO_KEYCLOAK_REALM
+  value: {{ .Values.keycloak.idrepoRealm | quote }}
+{{- end }}
```

- **What:** passes `idrepoRealm` (`mosip`, from 1.5) to the app as `IDREPO_KEYCLOAK_REALM`.
- **Why:** the app reads it to get its ID Repo token from `mosip` while people log in to `register-id`.

### 2.2 The staff address (optional)

```diff
+{{- if .Values.keycloak.deskRedirectUri }}
+- name: KEYCLOAK_DESK_REDIRECT_URI
+  value: {{ .Values.keycloak.deskRedirectUri | quote }}
+{{- end }}
```

- **What:** passes the staff return address, only when it is set.
- **Why:** the Kit does not set it. The app then builds it from the login address: `/api/login/callback` becomes `/api/desk/login/callback`. That is the address added in 1.11 b.

### 2.3 The face secret

```diff
-{{- range $key := list ... "EMAIL_PASSWORD" "SMTP_PASSWORD" }}
+{{- range $key := list ... "EMAIL_PASSWORD" "SMTP_PASSWORD" "FACE_LOGIN_REDEEM_SECRET" }}
```

- **What:** the app reads each secret on this list from the Kubernetes Secret.
- **Why:** this is how the app gets `FACE_LOGIN_REDEEM_SECRET` (made in 1.4 and 1.6). The secret is required: if it is missing from the Secret, the app does not start.

## File 3. `chart/values.yaml`: the chart's settings list

```diff
-## reader or custodian.
+## reader, officer, or admin. See docs/access.md. reader is the usual automation role.
+  ## https://register.<domain>/api/desk/login/callback — derived from redirectUri when empty.
+  deskRedirectUri: ""
+## FACE_LOGIN_REDEEM_SECRET (shared with the Keycloak face-login plug-in's "Redeem secret"; ...)
```

- **What:** the list of settings the chart accepts, with a comment for each. It adds `deskRedirectUri`, documents the face secret, and corrects the roles comment.
- **Why:** it is part of the v0.1.0 chart. The Kit copies the chart exactly, so the file must match the release.

## File 4. `source-manifest.json`: the version the Kit runs

```diff
-"commit": "942cb55...",
+"commit": "5e0b3df5df1fc5d79a9b277b6a361b0a68d15074",
-"digest": "sha256:7f1784eb...",
+"digest": "sha256:2d4af3cb6d74bc327a44143a90dbc1341e5f0e2a6c06bcb040f62a0122b1b4ea",
-"chart/templates/deployment.yaml": "9239c304...",
+"chart/templates/deployment.yaml": "9eb2e1db...",
-"chart/values.yaml": "e1e1c0cd...",
+"chart/values.yaml": "f28bcc18...",
```

- **What:**
  - `commit` and `digest`: register-id v0.1.0 (the release's commit and app image).
  - The two chart lines: the fingerprint (SHA-256) of each changed chart file.
- **Why:**
  - The deploy installs this digest when `image_digest` is left empty. Without the change, the Kit keeps installing the old version.
  - The Kit compares every chart file with its fingerprint and refuses a file that does not match. New chart files need new fingerprints.

## File 5. `scripts/operations/public_access_routes.py`: what the internet may open

The Kit lets the public reach only the addresses on this list. Everything else is blocked.

### 5.1 The camera script

```diff
-_REGISTER_PREFIX = ('/enroll/', '/prove/', '/id/', '/assets/', '/models/')
+_REGISTER_PREFIX = ('/enroll/', '/prove/', '/id/', '/assets/', '/models/', '/keycloak-face/')
```

- **What:** opens `https://register.<domain>/keycloak-face/...` to the public.
- **Why:** Keycloak's login page loads the camera script and its style from there. Blocked, the login page shows no camera. The face models (`/models/`) were already open.

### 5.2 The login pages move to the new realm

```diff
-('=', '/auth/realms/mosip/protocol/openid-connect/auth', 'GET'),
-('=', '/auth/realms/mosip/login-actions/authenticate', 'GET POST'),
-('=', '/auth/realms/mosip/login-actions/required-action', 'GET POST'),
+('=', '/auth/realms/register-id/protocol/openid-connect/auth', 'GET'),
+('=', '/auth/realms/register-id/login-actions/authenticate', 'GET POST'),
+('=', '/auth/realms/register-id/login-actions/required-action', 'GET POST'),
```

- **What:** the three Keycloak login addresses open to the public are now in realm `register-id`:
  - `auth`: the login page opens.
  - `login-actions/authenticate`: the UIN, face result or password is sent.
  - `login-actions/required-action`: Keycloak asks for an extra step, for example a new password.
- **Why:** people now log in in `register-id`. The `mosip` login pages are no longer needed by the public, so they are closed.

### 5.3 Three pages that v0.1.0 calls

```diff
-_REGISTER_GET = ('/', '/prove', '/id', '/api/login/start', '/api/login/callback',
-                 '/api/login/session', '/api/me/activity')
+_REGISTER_GET = ('/', '/prove', '/id', '/login', '/api/login/start', '/api/login/callback',
+                 '/api/login/session', '/api/me', '/api/me/activity')
-                  '/api/enroll/ticket', '/api/enroll', '/api/authenticate', '/api/applications')
+                  '/api/enroll/ticket', '/api/enroll', '/api/authenticate', '/api/applications', '/api/prove/lookup')
```

- **What:** opens three more register-id addresses to the public:
  - `GET /api/me`: the My ID page reads the person's own record. It answers only to a logged-in person.
  - `GET /login`: where register-id sends the browser when a login fails or is cancelled.
  - `POST /api/prove/lookup`: the Prove page checks that the ID number exists before it opens the camera.
- **Why:** the list was written for an older register-id version. v0.1.0's pages call these three addresses. Without them, a person on the public internet would log in, and then My ID would not open.
- **Still closed:** the Desk, Staff and Admin pages, their APIs, and the old in-app face login (`/login/face`, `/api/login/face`). The Keycloak face step does not use the old ones.

### 5.4 The comment

```diff
-# Paths in dpi-register-id revision 942cb55...
+# Paths in dpi-register-id revision 5e0b3df... (v0.1.0). /keycloak-face/ is the face script the Keycloak login page loads.
+# People log in to register-id in its own realm, register-id (app_register_id.APP_REALM); the mosip realm's login pages stay private.
+# /login is where a failed login lands; /api/me is My ID's own record; /api/prove/lookup is the Prove page's ID check.
```

- **Why:** records which register-id version the list matches, and why the paths changed.

## Files 6 and 7. `public_entry_probe.py` and `reference_capacity.py`: the Kit's checks

```diff
-auth = '/auth/realms/mosip/protocol/openid-connect/auth?' + urlencode({
+auth = '/auth/realms/register-id/protocol/openid-connect/auth?' + urlencode({
```

- **What:** both scripts open register-id's login page to check that it works. `public_entry_probe.py` checks the public entry. `reference_capacity.py` checks a separate listener.
- **Why:** the login page is now in realm `register-id`. With the old address, they would test the wrong realm, and the `mosip` page is now blocked (5.2), so the checks would fail.

## File 8. `tests/test_app_register_id.py`: tests for the deploy script

### 8.1 The fake Keycloak knows about realms

```diff
-self.clients = {name: {...} for name in ('mosip-regproc-client', 'realm-management')}
+self.realms = {'mosip': {'realm': 'mosip'}}
+self.clients = {'mosip': {name: {...} for name in ('mosip-regproc-client', 'realm-management')}}
+self.roles = {'mosip': set()}
```

- **What:** the tests use a fake Keycloak, not a real one. It now keeps realms, and clients and roles per realm. It can create and update a realm, and answers "not found" (404) for a realm that does not exist.
- **Why:** the old fake had only one realm, so it could not test where each client lands.

### 8.2 The existing test now checks both realms

```diff
-self.assertEqual(self.admin.clients['register-id']['redirectUris'], ['https://register.e1.example.org/api/login/callback'])
+self.assertEqual(login['redirectUris'], ['https://register.e1.example.org/api/login/callback', 'https://register.e1.example.org/api/desk/login/callback'])
+self.assertEqual(sorted((r, m['name']) for r, _, m in self.admin.mappers), [('mosip', 'mosip-audience'), ('register-id', 'uin')])
```

- **What:** checks:
  - the login client has both addresses;
  - the `uin` mapper is in `register-id`, and the audience mapper is in `mosip`;
  - the admin client's permissions are in `register-id`;
  - the secrets match the clients.
- **Why:** the expected results changed with the new realm.

### 8.3 New test: people log in to the app's own realm

```diff
+def test_people_log_in_to_a_realm_of_its_own_and_the_mosip_realm_gets_only_the_identity_client(self):
```

- **What:** after a deploy, checks:
  - realm `register-id` exists, is on, allows email login, and carries the mark and the Frontend URL `https://iam.<domain>/auth`;
  - its roles are `officer` and `admin`;
  - it holds the login and admin clients;
  - `mosip` got only the ID Repo client;
  - nothing changed `mosip`'s roles or login flows;
  - the app is told realm `register-id` and ID Repo realm `mosip`.
- **Why:** this is the main promise of the change: register-id gets its own realm, and MOSIP's realm stays as it was.

### 8.4 New test: an existing realm gets the Frontend URL and keeps its mark

```diff
+def test_a_realm_made_before_the_frontend_url_gets_it_and_keeps_its_mark(self):
```

- **What:** starts with a realm `register-id` that the Kit made without a Frontend URL, then deploys. The realm must get the Frontend URL and keep all its other attributes, the Kit's mark included. A second deploy must change nothing.
- **Why:** covers a realm made before this setting was added. If the update lost the mark, the next deploy would refuse the Kit's own realm.

### 8.5 New test: a realm the Kit did not make is refused

```diff
+def test_a_realm_of_the_same_name_that_is_not_ours_is_refused_before_any_change(self):
```

- **What:** creates a realm `register-id` without the Kit's mark, then deploys. The deploy must stop with `keycloak_realm_exists_and_is_not_ours`, and must have changed nothing.
- **Why:** proves the safety check (1.9) runs before any change.

### 8.6 The remove test keeps the realm

```diff
-self.assertEqual(set(self.admin.clients), {'mosip-regproc-client', 'realm-management'})
+self.assertEqual(set(self.admin.clients['mosip']), {'mosip-regproc-client', 'realm-management'})
+self.assertEqual(set(self.admin.clients['register-id']), {'realm-management'})
+self.assertIn('register-id', self.admin.realms)
```

- **What:** after `remove`, the app's clients are gone from both realms, and realm `register-id` still exists.
- **Why:** checks 1.12.

## File 9. `tests/test_public_access_routes.py`: tests for the public list

```diff
+(reg, '/keycloak-face/register-id-face.js', 'GET'),
+(reg, '/login?notice=failed', 'GET'), (reg, '/api/me', 'GET'), (reg, '/api/prove/lookup', 'POST'),
+(iam, '/auth/realms/register-id/protocol/openid-connect/auth?client_id=register-id', 'GET'),
+(iam, '/auth/realms/register-id/login-actions/authenticate?session_code=x', 'POST'),
 ...
+(iam, '/auth/realms/register-id/account/', 'GET'),
+(iam, '/auth/realms/mosip/protocol/openid-connect/auth?client_id=register-id', 'GET'),
+(reg, '/login/face', 'GET'), (reg, '/api/login/face', 'POST'), (reg, '/api/me', 'POST'), (reg, '/api/desk/login/start', 'GET'),
```

- **What:**
  - Must be open: the camera script, the 2 login addresses in `register-id`, and the 3 pages from 5.3.
  - Must stay blocked: `register-id`'s account page, the old login page in `mosip`, the old in-app face login, and the staff login.
- **Why:** checks file 5. It opens only what login needs, and closes the old `mosip` page.

---

## How we know it works on the Kit

### What was tested

| Test | Result |
|---|---|
| The patch applies on the Kit's `main` (commits `3e30ecc` and `405e762`; the newer one changes none of the 9 files) | Applies, 9 files. |
| The Kit's tests for register-id and the public list, run on Linux (`python:3.12-slim` with `nginx`, its `stream` module, `openssl` and `curl`, so the public-list tests run a real nginx) | 101 tests, OK (2 skipped: they need Helm and Ruby). Without the patch: 98 tests, OK. |
| The same tests on a copy of the Kit made for another sandbox, with the same 9 files | The patch applies; its 3 new tests pass. The same 2 tests fail there with and without the patch: that copy's config does not have the environment those tests expect. |
| The Kit's whole test suite, with and without the patch | The same counts both times. Some Kit tests need tools a plain container lacks (for example Terraform) and fail in both runs; the patch adds no failure. |
| The patched script against a real Keycloak 16.1.1: deploy twice, `remove`, deploy again | Realm, roles, 3 clients, `uin` mapper and permissions created; the admin client gets a token in `register-id`; a second deploy changes nothing and does not fail; a foreign environment is refused; `remove` keeps the realm. |
| The Frontend URL, on a real Keycloak 16.1.1 reached on a different address than the Frontend URL (like the Kit's internal address) | The login form and the token use `https://iam.<domain>/auth`. A realm without it gets it, and keeps its mark. With a token from the internal address, the admin client lists users (200) and creates a user (201), as at enrolment. |
| The Kit's chart, rendered with Helm from the patched script's settings | Uses the v0.1.0 image, `KEYCLOAK_REALM=register-id`, `IDREPO_KEYCLOAK_REALM=mosip`, the login address and the face secret. |
| The digest in file 4 against register-id's v0.1.0 release build | The same: `sha256:2d4af3cb…`. |
| The jar on the v0.1.0 release page | SHA-256 `62094853…afbe55`, as in the setup guide. |
| The jar folder in the Kit's real Keycloak image (`mosipid/mosip-artemis-keycloak:1.3.0`) | `/opt/bitnami/keycloak/standalone/deployments/` exists, with MOSIP's own plug-ins in it. |
| The addresses the camera page uses | `/keycloak-face/` and `/models/` on the register host, and Keycloak's `login-actions/authenticate`: all on the public list. Keycloak checks the face with register-id inside the cluster, not over the internet. |

### What only the real Kit can prove

- **The real deploy.** The GitHub workflow and the Kit's AWS and cluster access cannot run outside the Kit. Run `check` first: it changes nothing, and it stops early if realm `register-id` or a client already exists without the Kit's mark.
- **The Kit's Keycloak image.** The tests used Keycloak 16.1.1. The Kit runs `mosip-artemis-keycloak:1.3.0`, which is MOSIP's build of the same Keycloak 16.1.1. The admin calls the script makes are standard Keycloak 16 calls.
- **Face login end to end.** It needs the jar (step 3) and the login flow (step 4) on the Kit. Step 6 of [kit-keycloak-setup.md](kit-keycloak-setup.md) checks it.

If the deploy fails, the Kit's workflow stops and reports the reason (for example `keycloak_realm_exists_and_is_not_ours`). The script checks ownership before it changes anything in Keycloak.
