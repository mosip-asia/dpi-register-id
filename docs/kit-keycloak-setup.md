# Set up register-id v0.1.0 on the Sandbox Kit

After this setup, people log in to register-id on Keycloak's login page, in a realm of its own, `register-id`:

1. They type their ID number (UIN), username or email.
2. A person with a face gets the camera. Everyone else gets the password form. A person with both can switch with "Try Another Way".

MOSIP's realm `mosip` keeps its own login. It only holds the client register-id uses to read ID Repo.

The examples use the domain `sandboxkit.sandbox-a.dpi.ait.ac.th`. If your sandbox has another domain, use yours.

## Steps, in order

| Step | What | How often |
|---|---|---|
| 1 | Update the Kit's deploy script (`scripts/diagnostics/app_register_id.py`) with the patch, and merge it | once for v0.1.0 |
| 2 | Deploy register-id v0.1.0 | each register-id release |
| 3 | Install the plug-in jar in Keycloak | once per plug-in version, and after a Keycloak restart until it is permanent |
| 4 | Make the login flow in realm `register-id` | once |
| 5 | Give the first admin the `admin` role | once |
| 6 | Check | after each step 2 |

Do step 1 before step 2: without the patch, the deploy still uses realm `mosip`. Do steps 3 and 4 after step 2: step 2 makes the realm and the secret that step 4 needs.

## What the deploy makes by itself (no manual work)

Step 2 makes these, on every deploy. Do **not** make them by hand:

| What | Where to see it after step 2 |
|---|---|
| Realm `register-id`, with roles `officer` and `admin` | Admin console, realm list (top left) → `register-id` → **Roles** |
| Client `register-id`: login, PKCE, callbacks `/api/login/callback` and `/api/desk/login/callback`, `uin` claim | realm `register-id` → **Clients** → `register-id` → **Settings** and **Mappers** |
| Client `register-id-admin`: `manage-users` and `view-users` | realm `register-id` → **Clients** → `register-id-admin` → **Service Account Roles** |
| Client `register-id-idrepo`, ID Repo roles (unchanged) | realm `mosip` → **Clients** → `register-id-idrepo` |
| App settings `KEYCLOAK_REALM=register-id`, `IDREPO_KEYCLOAK_REALM=mosip`, secret `FACE_LOGIN_REDEEM_SECRET` | `kubectl -n register-id get deployment register-id -o yaml` (env), `kubectl -n register-id get secret register-id` |

Why not by hand:

- **App settings.** The deploy writes them again each time, so a change by hand is gone at the next deploy.
- **Realm and clients.** The deploy marks what it makes. It refuses a realm or client with the same name that it did not make, and stops with `keycloak_realm_exists_and_is_not_ours` or `keycloak_client_exists_and_is_not_ours`.

### Phi Jo's realm JSON and auto-import are not used on the Kit

- `scripts/generate-keycloak-realm.py` (PR #18) writes a whole new realm as a JSON file: realm, clients, flow and first admin. Keycloak imports such a file only as a **new** realm. On the Kit, step 2 has already made the realm, and Keycloak 16's partial import cannot add a login flow to an existing realm. The JSON's secrets would also not match the app's.
- The auto-import (PR #19) is in `docker-compose.mosip-init.yml`, which is local Docker Compose only.

Use them on your own computer and on other Keycloaks. On the Kit, use steps 1 to 5.

## Step 1. Update the Kit's deploy script

Apply `docs/sandbox-kit-face-login.patch` to `mosip-asia/sandbox-kit` and merge it. How: [sandbox-kit-face-login-changes.md](sandbox-kit-face-login-changes.md).

## Step 2. Deploy

1. Connect the WireGuard VPN ([guide](https://github.com/mosip-asia/sandbox-kit/wiki/Connect-to-Sandbox-Kit-with-WireGuard-VPN)).
2. GitHub → `mosip-asia/sandbox-kit` → **Actions** → **Sandbox Kit application update** → **Run workflow**:

   | Field | Value |
   |---|---|
   | operation | `check` first, then `deploy` |
   | environment | the sandbox's environment ID |
   | chain_id | the current chain ID |
   | image_digest | leave empty: step 1 pins v0.1.0 |

3. The run must end green. `deploy` makes everything in the table above.

## Step 3. Install the plug-in jar

You need `kubectl` access to namespace `keycloak` on the Main cluster.

1. Download the jar from the [v0.1.0 release](https://github.com/mosip-asia/dpi-register-id/releases/tag/v0.1.0) and check it:

   ```bash
   curl -LO https://github.com/mosip-asia/dpi-register-id/releases/download/v0.1.0/register-id-face-login.jar
   sha256sum register-id-face-login.jar
   ```

   It must print `62094853d063f7d6303a50cb681ebac40f6a21358731d230972e983216afbe55`.

2. Find the Keycloak pod and copy the jar into its plug-in folder. Keycloak loads it while it runs.

   ```bash
   kubectl -n keycloak get pods
   kubectl -n keycloak cp register-id-face-login.jar <keycloak-pod>:/opt/bitnami/keycloak/standalone/deployments/register-id-face-login.jar
   ```

   The Kit's Keycloak image is `mosipid/mosip-artemis-keycloak:1.3.0` (Keycloak 16.1.1). MOSIP's own plug-ins are in the same folder.

3. Within a minute the log must show:

   ```bash
   kubectl -n keycloak logs <keycloak-pod> --since=5m | grep register-id-face-login
   ```

   ```text
   Deployed "register-id-face-login.jar"
   ```

   A few `WARN` lines about a "private module" or an "internal SPI" are normal.

4. In the admin console: **Admin** (top right) → **Server Info** → **Providers**. `register-id-face-login` must be listed under **authenticator**.

**After a Keycloak restart the copied jar is gone.** Copy it again, until the Kit installs it for good (for example an init container that downloads the release file and checks the SHA-256). Keep it in `standalone/deployments`: from the `providers` folder, Keycloak 16 does not find the camera page.

## Step 4. Login flow in realm `register-id`

Open `https://iam.sandboxkit.sandbox-a.dpi.ait.ac.th/auth/admin/` and sign in as the Keycloak admin. Select the realm **register-id** in the list at the top left. Every step below is in that realm.

First, read the redeem secret that step 2 made. You paste it in 4.6.

```bash
kubectl -n register-id get secret register-id -o jsonpath='{.data.FACE_LOGIN_REDEEM_SECRET}' | base64 -d; echo
```

**4.1** **Authentication** (left menu) → tab **Flows** → **New** (right).
- Alias: `register id face`
- Top Level Flow Type: `generic`
- **Save**

**4.2** In the new flow `register id face`: **Add execution** → Provider **Username Form** → **Save**. In its row, select **REQUIRED**.

**4.3** **Add flow** (in the same flow):
- Alias: `register id face or password`
- Flow Type: `generic`
- **Save**

In its row, select **REQUIRED**.

**4.4** In the row `register id face or password`: **Actions** → **Add execution** → Provider **Face** → **Save**. In the row **Face**, select **ALTERNATIVE**.

**4.5** In the row `register id face or password` again: **Actions** → **Add execution** → Provider **Password Form** → **Save**. In the row **Password Form**, select **ALTERNATIVE**.

The flow must now look like this:

| Row | Requirement |
|---|---|
| Username Form | REQUIRED |
| register id face or password | REQUIRED |
| &nbsp;&nbsp;&nbsp;&nbsp;Face | ALTERNATIVE |
| &nbsp;&nbsp;&nbsp;&nbsp;Password Form | ALTERNATIVE |

**4.6** In the row **Face**: **Actions** → **Config**:

| Field | Value |
|---|---|
| Alias | `register-id face login` |
| App base URL | `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th` |
| App internal URL | `http://register-id.register-id` |
| Redeem secret | the value from the command above |

**Save**. Paste the redeem secret only into this field, nowhere else.

**4.7** Tab **Bindings** → **Browser Flow** = `register id face` → **Save**.

This changes the login of realm `register-id` only. MOSIP's realm `mosip` does not change.

## Step 5. First admin

1. **Khin** enrols with her face at `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th` and sends her UIN to the Keycloak admin. Enrolment makes her login user in realm `register-id`: the username is the UIN, with no password.
2. **Keycloak admin**: realm **register-id** → **Users** → search the UIN → select the user → tab **Role Mappings** → **Available Roles**: `admin` → **Add selected**.

After this, Khin logs in on register-id's **Staff** page with her UIN and face, and gives `officer` and `admin` to others on the Admin page. Nobody needs the Keycloak console for roles again.

## Step 6. Check

1. `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th/keycloak-face/register-id-face.js` loads in the browser.
2. Enrol a test person → **My ID** → Keycloak asks for the UIN → camera → My ID opens.
3. **Staff** → UIN → camera → the Desk opens.

People who enrolled on the Kit before v0.1.0 have their login user in realm `mosip`. They cannot log in to My ID until they enrol again.

## If something goes wrong

| What you see | What to do |
|---|---|
| The page stays on "Getting the face check ready…" | Open the script URL from step 6.1. If it does not load, step 2 did not deploy v0.1.0. Also check **Realm Settings → Security Defenses**: the Content-Security-Policy must not block scripts from the register host. The default value is fine. |
| No **Face** in the provider list (4.4) | Step 3 is not done, or Keycloak restarted. Copy the jar again. |
| "Face login is not available right now" | Keycloak cannot reach register-id. Check the App internal URL in 4.6 (`http://register-id.register-id`) and that step 2 ended green. |
| "The face did not match this ID" every time, even for the right person | The redeem secret in 4.6 does not match the Secret. Read it again with the command in step 4 and paste it. |
| The deploy stops with `..._exists_and_is_not_ours` | Someone made the realm or a client by hand. Delete that object, or rename it, and deploy again. |

## Later: update register-id without asking Mehul each time

The Kit runs a deploy only when a person with Write access to `mosip-asia/sandbox-kit` starts it. It refuses bots and other repositories' automation on purpose.

| Kind of change | How it reaches the Kit | Who |
|---|---|---|
| App code only (most changes) | Release `vX.Y.Z` → step 2 with `image_digest` = the new `sha256:…` | Khin, once she has Write access. No PR. |
| New public path, new chart value or secret | A Kit PR like `sandbox-kit-face-login.patch` | Khin writes it; Mehul reviews and merges. |
| New plug-in version | One-time Kit change: Keycloak loads the jar from the release by version + SHA-256. Then a one-line PR. | Khin writes it; Mehul merges. |
| The login flow (step 4) | One-time Kit change: the deploy also makes the flow. Then no console steps. | Khin writes it; Mehul merges. |

AWS, S3 and the object store belong to the Kit: its workflows sign in to AWS and keep their records there. register-id needs nothing from them. register-id gives the Kit the image digest, the jar on the release, and the chart in `helm/register-id`.
