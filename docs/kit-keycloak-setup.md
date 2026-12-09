# Set up register-id v0.1.0 on the Sandbox Kit

After this setup, people log in to register-id on Keycloak's login page, in a realm of its own, `register-id`:

1. They type their ID number (UIN), username or email.
2. A person with a face gets the camera. Everyone else gets the password form. A person with both can switch with "Try Another Way".

MOSIP's realm `mosip` keeps its own login. It only holds the client register-id uses to read ID Repo.

## Your sandbox's addresses

Every address below uses `<domain>`. Replace it with your sandbox's domain:

- `<domain>` = `<environment ID>.<dns_suffix>`, both from the Kit's `sandbox-kit.config.json`. The environment ID is the key under `environments`; `dns_suffix` is under `dns`.
- Example: environment `e1` and `dns_suffix` `example.org` give `<domain>` = `e1.example.org`.

| What | Address |
|---|---|
| Keycloak admin console | `https://iam.<domain>/auth/admin/` |
| register-id | `https://register.<domain>` |

Ask the person who deployed the Kit to confirm them.

## Where to run the commands

Steps 3 and 4 run `kubectl` commands. Run them on a computer that has:

- the WireGuard VPN connected ([guide](https://github.com/mosip-asia/sandbox-kit/wiki/Connect-to-Sandbox-Kit-with-WireGuard-VPN));
- `kubectl` with access to the Kit's Main cluster (namespaces `keycloak` and `register-id`). Usually this is the computer of the person who deployed the Kit.

Each command is given for Linux/macOS (bash) and for Windows (PowerShell). Use one of them.

## Steps, in order

| Step | What | How often |
|---|---|---|
| 1 | Update the Kit's deploy script (`scripts/diagnostics/app_register_id.py`) with the patch, and merge it | once for v0.1.0 |
| 2 | Deploy register-id v0.1.0 | each register-id release |
| 3 | Install the plug-in jar in Keycloak | once per plug-in version, and after a Keycloak restart until it is permanent |
| 4 | Make the login flow in realm `register-id` | once |
| 5 | Give the first admin the `admin` role | once |
| 6 | Check | after each step 2 |

Do them in this order:

1. Update the deploy script first. Without it, the deploy still uses realm `mosip`.
2. Then deploy. This makes realm `register-id` and the face secret.
3. Then install the jar. Any Keycloak restart removes a copied jar, so install it when the deploy and any downtime are over.
4. Then make the login flow. It needs the realm and the secret from step 2.

## What the deploy makes by itself (no manual work)

Step 2 makes these, on every deploy. Do **not** make them by hand:

| What | Where to see it after step 2 |
|---|---|
| Realm `register-id`, with roles `officer` and `admin`, and Frontend URL `https://iam.<domain>/auth` (as on realm `mosip`) | Admin console, realm list (top left) → `register-id` → **Roles**; **Realm Settings** → **General** → **Frontend URL** |
| Client `register-id`: login, PKCE, callbacks `/api/login/callback` and `/api/desk/login/callback`, `uin` claim | realm `register-id` → **Clients** → `register-id` → **Settings** and **Mappers** |
| Client `register-id-admin`: `manage-users` and `view-users` | realm `register-id` → **Clients** → `register-id-admin` → **Service Account Roles** |
| Client `register-id-idrepo`, ID Repo roles (unchanged) | realm `mosip` → **Clients** → `register-id-idrepo` |
| App settings `KEYCLOAK_REALM=register-id`, `IDREPO_KEYCLOAK_REALM=mosip`, secret `FACE_LOGIN_REDEEM_SECRET` | `kubectl -n register-id get deployment register-id -o yaml` (env), `kubectl -n register-id get secret register-id` |

Why not by hand:

- **App settings.** The deploy writes them again each time, so a change by hand is gone at the next deploy.
- **Realm and clients.** The deploy marks what it makes. It refuses a realm or client with the same name that it did not make, and stops with `keycloak_realm_exists_and_is_not_ours` or `keycloak_client_exists_and_is_not_ours`.

### The realm JSON and auto-import are not used on the Kit

- `scripts/generate-keycloak-realm.py` (PR #18) writes a whole new realm as a JSON file: realm, clients, flow and first admin. Keycloak imports such a file only as a **new** realm. On the Kit, step 2 has already made the realm, and Keycloak 16's partial import cannot add a login flow to an existing realm. The JSON's secrets would also not match the app's.
- The auto-import (PR #19) is in `docker-compose.mosip-init.yml`, which is local Docker Compose only.

Use them on your own computer and on other Keycloaks. On the Kit, use steps 1 to 5.

## Step 1. Update the Kit's deploy script

Apply `docs/sandbox-kit-face-login.patch` to `mosip-asia/sandbox-kit` and merge it. How: [sandbox-kit-face-login-changes.md](sandbox-kit-face-login-changes.md).

## Step 2. Deploy

No VPN is needed for this step: the workflow connects to the Kit by itself.

1. GitHub → `mosip-asia/sandbox-kit` → **Actions** → **Sandbox Kit application update** → **Run workflow**:

   | Field | Value |
   |---|---|
   | operation | `check` first, then `deploy` |
   | environment | the sandbox's environment ID |
   | chain_id | the current chain ID |
   | image_digest | leave empty: step 1 pins v0.1.0 |

2. The run must end green. `deploy` makes everything in the table above.

## Step 3. Install the plug-in jar

**What this is:** the jar is the Keycloak plug-in that adds the **Face** step to Keycloak's login. It goes into the folder inside the Keycloak pod where Keycloak loads plug-ins. Without it, step 4.4 has no **Face** to choose.

Run these on the computer from "Where to run the commands".

**3.1** Download the jar from the [v0.1.0 release](https://github.com/mosip-asia/dpi-register-id/releases/tag/v0.1.0), and check that it is the right file.

bash:

```bash
curl -LO https://github.com/mosip-asia/dpi-register-id/releases/download/v0.1.0/register-id-face-login.jar
sha256sum register-id-face-login.jar
```

PowerShell:

```powershell
curl.exe -LO https://github.com/mosip-asia/dpi-register-id/releases/download/v0.1.0/register-id-face-login.jar
Get-FileHash .\register-id-face-login.jar -Algorithm SHA256
```

The value must be `62094853d063f7d6303a50cb681ebac40f6a21358731d230972e983216afbe55` (PowerShell prints it in capitals; that is the same value). If it is different, do not continue: download it again.

**3.2** Find the Keycloak pod's name:

```bash
kubectl -n keycloak get pods
```

The Kit runs one Keycloak pod. Its name is in the first column, usually `keycloak-0`. Below, `<keycloak-pod>` means that name.

**3.3** Copy the jar into the pod's plug-in folder. Run it in the folder where you downloaded the jar (same command in bash and PowerShell):

```bash
kubectl -n keycloak cp register-id-face-login.jar <keycloak-pod>:/opt/bitnami/keycloak/standalone/deployments/register-id-face-login.jar -c keycloak
```

Example: `kubectl -n keycloak cp register-id-face-login.jar keycloak-0:/opt/bitnami/keycloak/standalone/deployments/register-id-face-login.jar -c keycloak`

Keycloak loads it while it runs: no restart. The Kit's Keycloak image is `mosipid/mosip-artemis-keycloak:1.3.0` (Keycloak 16.1.1). MOSIP's own plug-ins are in the same folder. If `-c keycloak` gives "container not found", run `kubectl -n keycloak get pod <keycloak-pod> -o jsonpath='{.spec.containers[*].name}'` and use the name it prints.

**3.4** Within a minute, check that Keycloak loaded it.

bash:

```bash
kubectl -n keycloak logs <keycloak-pod> -c keycloak --since=5m | grep register-id-face-login
```

PowerShell:

```powershell
kubectl -n keycloak logs <keycloak-pod> -c keycloak --since=5m | Select-String register-id-face-login
```

It must show `Deployed "register-id-face-login.jar"`. A few `WARN` lines about a "private module" or an "internal SPI" are normal.

**3.5** In the admin console: **Admin** (top right) → **Server Info** → **Providers**. `register-id-face-login` must be listed under **authenticator**.

**After a Keycloak restart the copied jar is gone.** Do 3.2 to 3.5 again, until the Kit installs it for good (for example an init container that downloads the release file and checks the SHA-256). Keep it in `standalone/deployments`: from the `providers` folder, Keycloak 16 does not find the camera page.

## Step 4. Login flow in realm `register-id`

**Who does it:** the Keycloak admin, by hand in the admin console. The deploy (step 2) makes the realm, but not this login flow: 4.1 to 4.7 are manual clicks.

**What it does:** it tells realm `register-id` to log people in with two stages: first the UIN, then the face (or the password).

**4.0 Read the redeem secret.** Step 2 made a secret, `FACE_LOGIN_REDEEM_SECRET`, and stored it in the Kubernetes Secret `register-id`. register-id and Keycloak must both have the same value: register-id already has it, and you paste it into Keycloak in 4.6. This command prints it (Kubernetes stores it in base64, so the command decodes it):

bash:

```bash
kubectl -n register-id get secret register-id -o jsonpath='{.data.FACE_LOGIN_REDEEM_SECRET}' | base64 -d; echo
```

PowerShell:

```powershell
$b64 = kubectl -n register-id get secret register-id -o jsonpath='{.data.FACE_LOGIN_REDEEM_SECRET}'
[Text.Encoding]::UTF8.GetString([Convert]::FromBase64String($b64))
```

It prints one line of about 64 letters and numbers. Keep it for 4.6. Do not send it in chat or save it in a file.

Then open `https://iam.<domain>/auth/admin/` and sign in as the Keycloak admin. Select the realm **register-id** in the list at the top left. Every step below is in that realm.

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
| App base URL | `https://register.<domain>` |
| App internal URL | `http://register-id.register-id` |
| Redeem secret | the value from 4.0 |

**Save**. Paste the redeem secret only into this field, nowhere else.

**4.7** Tab **Bindings** → **Browser Flow** = `register id face` → **Save**.

This changes the login of realm `register-id` only. MOSIP's realm `mosip` does not change.

## Step 5. First admin

1. **The first admin** enrols with their face at `https://register.<domain>` and sends their UIN to the Keycloak admin. Enrolment makes their login user in realm `register-id`: the username is the UIN, with no password.
2. **Keycloak admin**: realm **register-id** → **Users** → search the UIN → select the user → tab **Role Mappings** → **Available Roles**: `admin` → **Add selected**.

After this, the first admin logs in on register-id's **Staff** page with their UIN and face, and gives `officer` and `admin` to others on the Admin page. Nobody needs the Keycloak console for roles again.

The Staff pages are not on the public internet entry. Staff connect the WireGuard VPN first.

## Step 6. Check

1. `https://register.<domain>/keycloak-face/register-id-face.js` loads in the browser.
2. Enrol a test person → **My ID** → Keycloak asks for the UIN → camera → My ID opens.
3. With the VPN connected: **Staff** → UIN → camera → the Desk opens.

People who enrolled on the Kit before v0.1.0 have their login user in realm `mosip`. They cannot log in to My ID until they enrol again.

## If something goes wrong

| What you see | What to do |
|---|---|
| The page stays on "Getting the face check ready…" | Open the script URL from step 6.1. If it does not load, step 2 did not deploy v0.1.0. Also check **Realm Settings → Security Defenses**: the Content-Security-Policy must not block scripts from the register host. The default value is fine. |
| No **Face** in the provider list (4.4) | Step 3 is not done, or Keycloak restarted. Do 3.2 to 3.5 again. |
| "Face login is not available right now" | Keycloak cannot reach register-id. Check the App internal URL in 4.6 (`http://register-id.register-id`) and that step 2 ended green. |
| "The face did not match this ID" every time, even for the right person | The redeem secret in 4.6 does not match the Secret. Read it again with 4.0 and paste it. |
| The deploy stops with `..._exists_and_is_not_ours` | Someone made the realm or a client by hand. Delete that object, or rename it, and deploy again. |
| My ID or the Desk logs people out after about 5 minutes | A new realm uses Keycloak's default 5-minute token, and register-id's session follows it. Compare realm `register-id` with realm `mosip`: **Realm Settings** → **Tokens** → **Access Token Lifespan**. Set the same value in `register-id`. The deploy does not change it. |
