# Set up register-id face login on the Sandbox Kit

After this setup, everyone logs in to register-id with their ID number (UIN) and face. Keycloak cannot check a face by itself, so it needs a plug-in (step 2) and a few settings (steps 3 to 7).

Do this **one time** on each sandbox, right after step 1. Register-id updates later do not need it again. Until it is done, nobody can log in to register-id.

The examples use the domain `sandboxkit.sandbox-a.dpi.ait.ac.th`. If your sandbox has another domain, use yours.

## Before you begin

You need:
- The sandbox-kit change for face login merged into `main` (new secret `FACE_LOGIN_REDEEM_SECRET`, staff redirect URI, updated chart).
- The WireGuard VPN ([guide](https://github.com/mosip-asia/sandbox-kit/wiki/Connect-to-Sandbox-Kit-with-WireGuard-VPN)).
- `kubectl` access to the sandbox's Main cluster, namespaces `keycloak` and `register-id` (steps 2 and 4).
- The Keycloak admin (root) sign-in for `https://iam.sandboxkit.sandbox-a.dpi.ait.ac.th/auth/admin/` (steps 3 to 7). It is stored in AWS.
- `register-id-face-login.jar` from the register-id team. Check it: `sha256sum register-id-face-login.jar` must print `964932aa5da3ad3672dd838ab7dd163b6b0f2d6fc0dcec763e7501af8f6ce1db`. It is built for Keycloak 16.1.1 on Java 11 and contains no secrets.

## 1. Deploy register-id

Follow [Update register-id without redeploying MOSIP](https://github.com/mosip-asia/sandbox-kit/wiki/Update-register%E2%80%90id-without-redeploying-MOSIP) (`check`, then `deploy`) with this image digest:

```
sha256:6ee64a3809c7a8ee60a9b31f1a8110666806db35f0a3b581ab11c38872cb6d3a
```

The deploy creates `FACE_LOGIN_REDEEM_SECRET` and adds the staff redirect URI.

## 2. Install the plug-in jar

1. Find the Keycloak pod:

   ```bash
   kubectl -n keycloak get pods
   ```

2. Find Keycloak's `standalone/deployments` folder. Keycloak 16 loads a jar dropped there while it runs, with no restart. The path depends on the image (`mosipid/mosip-artemis-keycloak`); this prints the one that exists:

   ```bash
   kubectl -n keycloak exec <keycloak-pod> -- ls -d /opt/bitnami/keycloak/standalone/deployments /opt/jboss/keycloak/standalone/deployments
   ```

   Do not use a `providers` folder for a manual copy: Keycloak reads it only at start, and a restart removes the copied file.

3. Copy the jar into that folder:

   ```bash
   kubectl -n keycloak cp register-id-face-login.jar <keycloak-pod>:<folder>/register-id-face-login.jar
   ```

4. Check it loaded: in the admin console, open **Admin (top right) → Server Info → Providers**. Search the page for `register-id-face-login`. It must be listed under **authenticator**. If it is not there after a minute, check the Keycloak pod log for `register-id-face-login.jar`.

**Important.** A file copied into a running pod is lost when the pod restarts. After any Keycloak restart, copy the jar again. A permanent install (for example a Keycloak image with the jar inside) is a Sandbox Kit decision.

## 3. Login flow

A new Keycloak has no face login flow. You make one by copying the standard **Browser** flow and adding the plug-in to the copy. The red numbers in each picture match the numbers in the text. The pictures are from an empty Keycloak 16.1.1 with only the plug-in installed, the same starting point as the Kit.

Sign in to the Keycloak admin console. At the top left, make sure the realm is **Mosip**.

**3.1** In the left menu, select **Authentication** (1). In the drop-down (2), leave **Browser**. Select **Copy** (3).

![Authentication, Browser, Copy](images/kit-keycloak/3-01-flows.png)

**3.2** Type the name `register id face` (1). Select **Ok** (2).

![Name the copy](images/kit-keycloak/3-02-copy-name.png)

**3.3** Keycloak opens the copy. The drop-down now shows **Register Id Face** (1). It has the same rows as Browser; that is expected. Select **Add execution** (2).

![The new flow](images/kit-keycloak/3-03-new-flow.png)

**3.4** In **Provider** (1), pick **Register ID Face Login**. Select **Save** (2). If it is not in the list, the plug-in is not loaded: go back to step 2.

![Pick Register ID Face Login](images/kit-keycloak/3-04-add-execution.png)

**3.5** A new row **Register ID Face Login** appears at the bottom, set to DISABLED. Select its **REQUIRED** (1). Then select its up arrow (2) again and again until the row is at the top.

![New row: REQUIRED and up arrow](images/kit-keycloak/3-05-face-added.png)

**3.6** It must look like this: **Register ID Face Login** first, **REQUIRED** (1). Leave all other rows as they are. Because face login is REQUIRED, Keycloak skips the other rows in this flow, so register-id users never see a password form.

![Face login first and REQUIRED](images/kit-keycloak/3-06-face-first.png)

**3.7** On that row, select **Actions** (1), then **Config** (2).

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

The first admin is Khin. When steps 1 to 6 are done, tell Khin. Khin enrols with her face and name at `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th` and sends you her ID number (UIN). Enrolment creates her Keycloak user: the username is the UIN, with no password. Then give that user the `admin` role. The pictures use the example UIN `1234567890`.

**7.1** In the left menu, select **Users** (1). Type Khin's UIN in the search box (2) and press Enter. Select the user (3), using the ID link at the left of the row.

![Users, search the UIN](images/kit-keycloak/7-01-users.png)

**7.2** Open the **Role Mappings** tab (1). Under **Available Roles** (2), select `admin`. Select **Add selected** (3).

![Role Mappings: add admin](images/kit-keycloak/7-02-role-mappings.png)

**7.3** `admin` is now under **Assigned Roles** (1). Keycloak saves it right away.

![admin assigned](images/kit-keycloak/7-03-admin-assigned.png)

After this, Khin logs in on register-id's **Staff** page with her UIN and face, and gives `officer` and `admin` to others on register-id's Admin page. Nobody needs the Keycloak console for roles again.

## When to do this again

- **New sandbox:** all steps; it has a new Keycloak.
- **Keycloak restart:** step 2 only.
- **register-id `remove`, then deploy:** steps 4 and 5; `remove` deletes the `register-id` client.
- **Normal register-id update** (new digest only): nothing.
