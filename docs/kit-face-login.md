# Face login on the Sandbox Kit

Everyone signs in to register-id with their ID number (UIN) and their face: citizens on **My ID**, and officers and admins on **Staff**. A Keycloak 16.1.1 plug-in does this. This page lists what the Kit needs. Locally, `scripts/keycloak_face_login.py` does steps 3 to 6 for you.

> **Order matters.** This release removes password login and the old staff tokens. Once the new image runs, nobody can log in to My ID or Staff until sections A and B are done. Do A, then deploy, then B.
>
> **Repeat per environment.** A new Kit environment has a new Keycloak, so all of section B is done again. The Kit's `remove` deletes the `register-id` client, which also removes the flow override (B.4) and the `uin` mapper (B.5). If the Kit's `ensure_clients` added those two, they would survive.

How it works, in one line: Keycloak sends the browser to the app's face page. The app checks the face and gives a one-time code that lasts 60 seconds. The browser posts the code to Keycloak. Keycloak checks the code with the app, server to server, using a shared secret. Then Keycloak logs that UIN in.

## A. Before the deploy (sandbox-kit, `scripts/diagnostics/app_register_id.py`)

These are changes in the Kit's deploy script. Without them, face login cannot work, or it stops working at the next deploy.

1. **New secret key.** Add `FACE_LOGIN_REDEEM_SECRET` to `SECRET_KEYS`, with a long random value. The chart now requires this key. If it is missing, the pod does not start. If it is empty, every face login is refused.
2. **Staff callback.** The `register-id` login client needs both redirect URIs:
   - `https://register.<domain>/api/login/callback` (citizens)
   - `https://register.<domain>/api/desk/login/callback` (staff, and the staff sign-out return)

   The deploy script sets `redirectUris` on every deploy, so a URI added by hand in the console is lost at the next deploy. Add it in the script.
3. **Chart.** Vendor the chart from this release (it adds the `FACE_LOGIN_REDEEM_SECRET` secret reference).

**Good to know.** Kit Redis keeps everything in memory (`--save ''`). A Redis restart loses the following, though IDRepo and Keycloak keep their data:
- sessions;
- the audit log;
- locks;
- the Desk's citizen list. The real IDRepo has no list call, so the Desk lists the UINs enrolled through this app from the audit log. Any person can still be opened by typing the exact UIN.

## B. After the deploy (Kit Keycloak admin console, realm `mosip`)

Sign in with the Kit's **initial Keycloak admin** (the root). See the Kit wiki page *Access Sandbox Kit Credentials*. It needs AWS store-reader access.

### 1. Install the plug-in jar

Build it:

```
docker run --rm -v register-id-m2:/root/.m2 -v "<repo>/keycloak/face-login:/src" -w /src maven:3.9-eclipse-temurin-11 mvn -B clean package
```

The output is `keycloak/face-login/target/register-id-face-login.jar`, built for Keycloak 16.1.1 on Java 11.

Copy the jar into the Kit Keycloak's providers or deployments folder, then restart Keycloak. **To verify on the Kit:** the folder path. The Kit's Keycloak image appears to be `mosipid/mosip-artemis-keycloak` (verify), not `quay.io/keycloak/keycloak`. The way to install is still open (a manual step after deploy is preferred).

To check it is loaded: **Authentication → Flows → Add execution** lists **Register ID face login**.

### 2. Realm roles

The realm roles `officer` and `admin` must exist. Create any that are missing. Nothing else uses these names in register-id.

### 3. Flow

Copy the **browser** flow as `register id browser`. Then change it until it looks **exactly** like this. This is the working local flow (`level` 1 is inside the sub-flow above it):

| Level | Execution | Requirement |
|---|---|---|
| 0 | **register-id credentials** (new sub-flow, at the top) | REQUIRED |
| 1 | Register ID face login | ALTERNATIVE |
| 1 | Username Password Form | ALTERNATIVE |
| 0 | Cookie | ALTERNATIVE |
| 0 | Kerberos | DISABLED |
| 0 | Identity Provider Redirector | ALTERNATIVE |
| 0 | register id browser forms | ALTERNATIVE |
| 1 | Username Password Form | **DISABLED** |
| 1 | register id browser Browser - Conditional OTP | CONDITIONAL |

Steps in the console:
1. Add the sub-flow `register-id credentials` and set it to REQUIRED.
2. Use the up arrow until it is the first row.
3. Inside it, add **Register ID face login** and **Username Password Form**, both ALTERNATIVE.
4. In **register id browser forms**, set the old **Username Password Form** to DISABLED.

Open the face login execution's config (alias `register-id face login`) and set:

| Key | Value |
|---|---|
| `appBase` | `https://register.<domain>` (the browser goes here) |
| `appInternalBase` | `http://register-id.register-id` (the app's Service, reached from the Keycloak pod) |
| `redeemSecret` | the same value as `FACE_LOGIN_REDEEM_SECRET` |

### 4. Bind the flow to the register-id client only

Go to **Clients → register-id → Advanced → Authentication Flow Overrides → Browser Flow**, and pick `register id browser`.

Do **not** change the realm's browser flow. Other MOSIP logins must keep their own flow. The deploy script keeps this override, because it only replaces the fields it sets.

### 5. `uin` token mapper on the register-id client

Go to **Clients → register-id → Mappers → Create**:
- Type: **User Attribute**
- Name: `uin`
- User attribute: `uin`
- Token claim name: `uin`
- JSON type: String
- Add to ID token, access token and userinfo: on

Without this mapper, My ID cannot find the citizen's UIN.

### 6. First admin

1. Enrol yourself at `https://register.<domain>`. Enrolment makes your Keycloak user (username = your UIN, no password).
2. The root gives that user the realm role `admin`: **Users → <UIN> → Role Mappings**.
3. Log in on **Staff** with your UIN and face. From then on, the Admin page gives and removes `officer` and `admin` by ID number. Nobody can change their own role there.

## C. Check

1. Open My ID. It goes to Keycloak, then the face page. After the face check you are back on My ID with your record.
2. Open Staff with the admin UIN. It opens the Admin console.
3. Give a second test UIN `officer`. That person logs in on Staff and lands on the Desk.

## To verify on the Kit's MOSIP version

Local testing used MOSIP IDRepo 1.2.0.1. Before relying on the Desk on the Kit, check that the Kit's IDRepo accepts the same calls:
- `GET /idrepository/v1/identity/idvid/{uin}`;
- `PATCH /idrepository/v1/identity/` with the UIN inside `request.identity` (Save, Delete face).

The UIN comes from the Kit's own generator at `http://idgenerator.kernel` (`GET /v1/idgenerator/uin`). The deploy script already sets this.
