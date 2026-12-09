# sandbox-kit change for register-id v0.1.0

This patch changes `mosip-asia/sandbox-kit` so the Kit deploys register-id **v0.1.0** in its own Keycloak realm, `register-id`, with face login. It is step 1 of [kit-keycloak-setup.md](kit-keycloak-setup.md).

- Applies on sandbox-kit `main`: tested on commits `3e30ecc` and `405e762`.
- Pins dpi-register-id commit `5e0b3df5df1fc5d79a9b277b6a361b0a68d15074` (v0.1.0) and image `ghcr.io/mosip-asia/dpi-register-id@sha256:2d4af3cb6d74bc327a44143a90dbc1341e5f0e2a6c06bcb040f62a0122b1b4ea`.

## How to apply (5 steps)

Use Linux or macOS. On Windows the Kit's tests fail even without the patch, because of `\` in paths.

1. Save `sandbox-kit-face-login.patch` anywhere, for example `~/Downloads/`.

2. In your sandbox-kit clone, make a branch from the latest `main` and apply the patch:

   ```bash
   cd path/to/sandbox-kit
   git fetch origin
   git checkout -b register-id-v0.1.0 origin/main
   git apply ~/Downloads/sandbox-kit-face-login.patch
   ```

   No output means it worked.

3. Check that exactly these 9 files changed:

   ```bash
   git status --short
   ```

   ```text
    M scripts/diagnostics/app_register_id.py
    M scripts/diagnostics/register-id/chart/templates/deployment.yaml
    M scripts/diagnostics/register-id/chart/values.yaml
    M scripts/diagnostics/register-id/source-manifest.json
    M scripts/operations/public_access_routes.py
    M scripts/operations/public_entry_probe.py
    M scripts/operations/reference_capacity.py
    M tests/test_app_register_id.py
    M tests/test_public_access_routes.py
   ```

4. Run the tests:

   ```bash
   python3 -m unittest tests.test_app_register_id tests.test_app_update_workflow tests.test_sensitive_debug_logs tests.test_public_access_routes tests.test_public_entry_verify tests.test_public_entry_status
   ```

   Expected: `Ran 101 tests ... OK`. The public-list tests run only when `nginx` (with its `stream` module), `openssl` and `curl` are installed; otherwise they are skipped. Other skips depend on whether Helm and Ruby are installed.

5. Commit, push and open a PR into `main`:

   ```bash
   git add -A
   git commit -m "register-id v0.1.0: own realm register-id, face login secret, staff callback"
   git push -u origin register-id-v0.1.0
   ```


## What the patch changes

| # | Change | Why |
|---|---|---|
| 1 | `app_register_id.py`: a realm of its own. New `APP_REALM = 'register-id'`. `ensure_realm()` creates it on the first deploy (enabled, email login allowed, marked with the environment like the clients, Frontend URL `https://iam.<domain>/auth` as on the `mosip` realm) and adds the realm roles `officer` and `admin`. A realm that exists without that Frontend URL gets it, and keeps its other attributes. `check_owned()` refuses a realm or client of these names that another environment or a person made, before anything changes; `deploy`, `check` and `remove` use it. `call()` takes a `realm` (default `mosip`, so existing calls do not change). | People log in to register-id without changing the `mosip` realm's login flow, which every MOSIP console uses. The Frontend URL makes Keycloak use the public HTTPS address in its pages and tokens, as it does for `mosip`. |
| 2 | `ensure_clients()`: the login client and the admin client go in `register-id`; the admin client gets `manage-users` and `view-users` of **that** realm's `realm-management`. The login client gets a `uin` claim mapper and the staff callback `/api/desk/login/callback`. The ID Repo client stays in `mosip`, unchanged. | The app manages its people in `register-id`, and still gets ID Repo tokens from `mosip`. The script never made the `uin` mapper before; it was a manual step. |
| 3 | `remove_clients()`: deletes the three clients and **keeps** the realm. | Deleting the realm would delete every person's login account. A later deploy reuses it. Please confirm this choice. |
| 4 | `values()`: `keycloak.realm = 'register-id'`, `keycloak.idrepoRealm = 'mosip'`. | The chart passes them as `KEYCLOAK_REALM` and `IDREPO_KEYCLOAK_REALM`. |
| 5 | `FACE_LOGIN_REDEEM_SECRET` in `SECRET_KEYS`, generated once in `secret_values()` and kept across deploys. | Keycloak's face step and register-id share it. |
| 6 | Re-vendor the chart from v0.1.0 (`helm/register-id`), unchanged, and update `source-manifest.json`. | The chart passes the new secret, the desk redirect URI and the ID Repo realm. |
| 7 | `public_access_routes.py`: the IAM login paths move from `/auth/realms/mosip/...` to `/auth/realms/register-id/...`; the register host adds `/keycloak-face/`, and three addresses v0.1.0's pages call: `GET /login`, `GET /api/me`, `POST /api/prove/lookup`. `public_entry_probe.py` and `reference_capacity.py` probe the login page in `register-id`. | Public users log in in the new realm; the Keycloak page loads the face script from register. The `mosip` realm's login pages are no longer public. Without the three addresses, My ID would not open after a public login, and the Prove page could not check an ID. Desk and Staff stay private. |

## Tests

- `tests/test_app_register_id.py`: the fake Keycloak now has realms. New tests check where each client lands, that `mosip` gets only the ID Repo client, that an existing realm gets the Frontend URL and keeps its mark, and that a foreign realm is refused before any change.
- `tests/test_public_access_routes.py`: the new paths are allowed; `register-id`'s account page, `mosip`'s login page, the old in-app face login and the staff login are denied.
- Checked in Linux (`python:3.12-slim` with `nginx`, `libnginx-mod-stream`, `openssl` and `curl`), on Kit `main` `405e762`:
  - `python3 -m unittest tests.test_app_register_id tests.test_app_update_workflow tests.test_sensitive_debug_logs tests.test_public_access_routes tests.test_public_entry_verify tests.test_public_entry_status`: `Ran 101 tests ... OK (skipped=2)`; without the patch, `Ran 98 tests ... OK (skipped=2)`.
  - The whole suite (`unittest discover -s tests`) was compared on an earlier version of this patch: same failures with and without it. Those failures need tools that a plain Python container lacks.
- Run against a real Keycloak 16.1.1 (two deploys, remove, redeploy):
  - the realm was created with its owner mark and the roles `officer` and `admin`;
  - the login client has both callbacks and the `uin` mapper;
  - the admin client has `manage-users` and `view-users` and gets a token in `register-id`;
  - the ID Repo client is in `mosip`;
  - another environment was refused;
  - `remove` kept the realm;
  - reached on another address than its Frontend URL, Keycloak put `https://iam.<domain>/auth` in the login form and the token; a realm without it got it and kept its mark; the admin client listed users and created a user.
