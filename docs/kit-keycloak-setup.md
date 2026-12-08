# Set up register-id face login on the Sandbox Kit

After this setup, everyone logs in to register-id on Keycloak's login page, in two steps: they type their ID number (UIN), then do a face check with the camera on the same Keycloak page. Keycloak cannot check a face by itself, so it needs a plug-in (step 2) and a few settings (steps 3 to 7).

The plug-in only shows the camera page and asks register-id, server to server, whether the face matches the UIN. Keycloak does not store any face. Faces stay in MOSIP ID Repo.

Do this **one time** on each sandbox, right after step 1. Register-id updates later do not need it again. Until it is done, nobody can log in to register-id.

The examples use the domain `sandboxkit.sandbox-a.dpi.ait.ac.th`. If your sandbox has another domain, use yours.

## Before you begin

You need:
- The sandbox-kit change for face login merged into `main` (new secret `FACE_LOGIN_REDEEM_SECRET`, staff redirect URI, updated chart).
- The WireGuard VPN ([guide](https://github.com/mosip-asia/sandbox-kit/wiki/Connect-to-Sandbox-Kit-with-WireGuard-VPN)).
- `kubectl` access to the sandbox's Main cluster, namespaces `keycloak` and `register-id` (steps 2 and 3.8).
- The Keycloak admin (root) sign-in for `https://iam.sandboxkit.sandbox-a.dpi.ait.ac.th/auth/admin/` (steps 3 to 7). It is stored in AWS.
- `register-id-face-login.jar`. The register-id team sends it to you as a file (it is not in Git). Check it: `sha256sum register-id-face-login.jar` must print `48a8068c7b2ae48a20beaaaa53a48912678a60f6aa6b6204c172183973fbafdb`. It is built for Keycloak 16.1.1 on Java 11 and contains no secrets.

## 1. Deploy register-id

Follow [Update register-id without redeploying MOSIP](https://github.com/mosip-asia/sandbox-kit/wiki/Update-register%E2%80%90id-without-redeploying-MOSIP) (`check`, then `deploy`). In `image_digest`, put the digest (`sha256:...`) that the register-id team sends you. It changes with each register-id release, so this page does not list it.

The deploy creates `FACE_LOGIN_REDEEM_SECRET` and adds the staff redirect URI. It must be a register-id image from the team's message: the camera page in step 3 loads its script from this image, and older images do not have it.

## 2. Install the plug-in jar

1. Find the Keycloak pod:

   ```bash
   kubectl -n keycloak get pods
   ```

2. Copy the jar into Keycloak's plug-in folder. Keycloak loads it while it runs: no restart.

   ```bash
   kubectl -n keycloak cp register-id-face-login.jar <keycloak-pod>:/opt/bitnami/keycloak/standalone/deployments/register-id-face-login.jar
   ```

   The Kit's Keycloak image is `mosipid/mosip-artemis-keycloak:1.3.0` (Keycloak 16.1.1, Java 11). MOSIP's own plug-ins (`recaptcha-login.jar`, `spi-keycloak.jar`) are in the same folder.

3. Check the pod log. Within a minute it must show:

   ```bash
   kubectl -n keycloak logs <keycloak-pod> --since=5m | grep register-id-face-login
   ```

   ```text
   Deployed "register-id-face-login.jar"
   ```

   A few `WARN` lines about a "private module" or an "internal SPI" are normal.

4. Check it in the console: in the admin console, open **Admin (top right) → Server Info → Providers**. Search the page for `register-id-face-login`. It must be listed under **authenticator**. If it is not there after a minute, check the Keycloak pod log for `register-id-face-login.jar`.

**Important.** A file copied into a running pod is lost when the pod restarts. After any Keycloak restart, copy the jar again. A permanent install (for example a Keycloak image with the jar inside) is a Sandbox Kit decision. Keep the jar in `standalone/deployments` in that case too: from the `providers` folder, Keycloak 16 does not find the plug-in's camera page and the login fails.

## 3. Login flow

A new Keycloak has no face login flow. You make a new, empty flow with two steps: **Username Form** (the person types their UIN), then **Register ID Face Login** (the camera page). The red numbers in each picture match the numbers in the text. The pictures are from an empty Keycloak 16.1.1 with only the plug-in installed, the same starting point as the Kit.

Sign in to the Keycloak admin console. At the top left, make sure the realm is **Mosip**.

**3.1** In the left menu, select **Authentication** (1). Select **New** (2).

![Authentication, New](images/kit-keycloak/3-01-flows.png)

**3.2** Type the alias `register id face` (1). Leave **Top Level Flow Type** as **generic** (2). Select **Save** (3).

![New flow](images/kit-keycloak/3-02-new-flow.png)

**3.3** Keycloak opens the new flow. The drop-down shows **Register Id Face** (1) and the flow is empty. Select **Add execution** (2).

![The empty flow](images/kit-keycloak/3-03-empty-flow.png)

**3.4** In **Provider** (1), pick **Username Form**. Select **Save** (2).

![Pick Username Form](images/kit-keycloak/3-04-username-form.png)

**3.5** Select **Add execution** again. In **Provider** (1), pick **Register ID Face Login**. Select **Save** (2). If it is not in the list, the plug-in is not loaded: go back to step 2.

![Pick Register ID Face Login](images/kit-keycloak/3-05-face-login.png)

**3.6** It must look like this: **Username Form** first (1), then **Register ID Face Login** (2), both **REQUIRED**. If **Register ID Face Login** is not REQUIRED, select its **REQUIRED**. The flow has no password step, so nobody sees a password form.

![Both rows REQUIRED](images/kit-keycloak/3-06-both-required.png)

**3.7** On the **Register ID Face Login** row (1), select **Actions**, then **Config** (2).

![Actions, Config](images/kit-keycloak/3-07-actions-config.png)

**3.8** Fill in the four fields, then **Save** (5):

| # | Field | Value |
|---|---|---|
| 1 | Alias | `register-id face login` |
| 2 | App base URL | `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th` |
| 3 | App internal URL | `http://register-id.register-id` |
| 4 | Redeem secret | the value printed by the command below |

![Face login settings](images/kit-keycloak/3-08-config.png)

```bash
kubectl -n register-id get secret register-id -o jsonpath='{.data.FACE_LOGIN_REDEEM_SECRET}' | base64 -d
```

Paste the secret only into this field. Do not post it anywhere.

The browser loads the camera script and face models from the **App base URL**. Keycloak checks the face with register-id at the **App internal URL**, using the secret.

## 4. Use the flow for register-id only

**4.1** In the left menu, select **Clients** (1), then **register-id** (2).

![Clients, register-id](images/kit-keycloak/4-01-clients.png)

**4.2** On the **Settings** tab, scroll to the bottom. Open **Authentication Flow Overrides** (1). Set **Browser Flow** to `register id face` (2). Select **Save** (3).

![Authentication Flow Overrides](images/kit-keycloak/4-02-override.png)

Do **not** change **Authentication → Bindings**. That would change the login of every MOSIP app in the realm.

## 5. Add the `uin` mapper

**5.1** Still in **Clients → register-id**, open the **Mappers** tab (1). Select **Create** (2).

![Mappers tab, Create](images/kit-keycloak/5-01-mappers.png)

**5.2** Fill in the form, then **Save** (7). Pick **Mapper Type** first: the other fields appear after it.

| # | Field | Value |
|---|---|---|
| 1 | Name | `uin` |
| 2 | Mapper Type | User Attribute |
| 3 | User Attribute | `uin` |
| 4 | Token Claim Name | `uin` |
| 5 | Claim JSON Type | String |
| 6 | Add to ID token, Add to access token, Add to userinfo | ON |

![The uin mapper](images/kit-keycloak/5-02-mapper.png)

Without it, My ID cannot find the person's UIN.

## 6. Realm roles

**Roles** (left menu), tab **Realm Roles**: make sure the realm roles `officer` and `admin` exist. Add any that are missing.

## 7. First admin

The first admin is the Infra Admin of register-id. When steps 1 to 6 are done, tell the Infra Admin. The Infra Admin enrols with their face and name at `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th` and sends you their ID number (UIN). Enrolment creates their Keycloak user: the username is the UIN, with no password. Then give that user the `admin` role. The pictures use the example UIN `1234567890`.

**7.1** In the left menu, select **Users** (1). Type the Infra Admin's UIN in the search box (2) and press Enter. Select the user (3), using the ID link at the left of the row.

![Users, search the UIN](images/kit-keycloak/7-01-users.png)

**7.2** Open the **Role Mappings** tab (1). Under **Available Roles** (2), select `admin`. Select **Add selected** (3).

![Role Mappings: add admin](images/kit-keycloak/7-02-role-mappings.png)

**7.3** `admin` is now under **Assigned Roles** (1). Keycloak saves it right away.

![admin assigned](images/kit-keycloak/7-03-admin-assigned.png)

After this, the Infra Admin logs in on register-id's **Staff** page with their UIN and face, and gives `officer` and `admin` to others on register-id's Admin page. Nobody needs the Keycloak console for roles again.

## If the camera page does not start

The login page shows "ID number …" but stays on "Getting the face check ready…":

1. Open `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th/keycloak-face/register-id-face.js` in a browser. It must load. If it does not, register-id is an older image: redo step 1 with the digest the team sent.
2. In the Keycloak admin console, open **Realm Settings → Security Defenses**. The **Content-Security-Policy** must not block scripts from the register-id host. The default value (`frame-src 'self'; frame-ancestors 'self'; object-src 'none';`) is fine.
