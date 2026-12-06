# Set up register-id face login on the Sandbox Kit

register-id no longer uses passwords. Everyone logs in with their ID number (UIN) and face: citizens on **My ID**, officers and admins on **Staff**. Keycloak cannot check a face by itself, so it needs a plug-in and a few settings. This page lists them.

Do this **once per sandbox**, after the register-id image with face login is deployed. Until it is done, nobody can log in to register-id. Enrolment still works.

How login works: register-id sends the user to Keycloak. Keycloak (through the plug-in) sends them to register-id's face page. After the face check, register-id gives a one-time code that lasts 60 seconds. Keycloak checks the code with register-id, server to server, using a shared secret, and logs the user in by UIN.

In the examples, the domain is `sandboxkit.sandbox-a.dpi.ait.ac.th`. Replace it with your sandbox's domain.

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

Sign in to the Keycloak admin console and select realm **mosip**.

1. **Authentication → Flows**: select **Browser**, then **Copy**. Name it `register id browser`.
2. In `register id browser`, select **Add flow**. Name it `register-id credentials`. Set it to **REQUIRED** and move it to the top with the up arrow.
3. On `register-id credentials`, select **Actions → Add execution** twice:
   - **Register ID face login**, set to ALTERNATIVE
   - **Username Password Form**, set to ALTERNATIVE
4. In `register id browser forms`, set **Username Password Form** to **DISABLED**.

The flow must look exactly like this (level 1 is inside the row above it):

| Level | Execution | Requirement |
|---|---|---|
| 0 | register-id credentials | REQUIRED |
| 1 | Register ID face login | ALTERNATIVE |
| 1 | Username Password Form | ALTERNATIVE |
| 0 | Cookie | ALTERNATIVE |
| 0 | Kerberos | DISABLED |
| 0 | Identity Provider Redirector | ALTERNATIVE |
| 0 | register id browser forms | ALTERNATIVE |
| 1 | Username Password Form | DISABLED |
| 1 | register id browser Browser - Conditional OTP | CONDITIONAL |

5. On **Register ID face login**, select **Actions → Config**. Set the alias to `register-id face login` and:

   | Key | Value |
   |---|---|
   | `appBase` | `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th` |
   | `appInternalBase` | `http://register-id.register-id` |
   | `redeemSecret` | the value printed by the command below |

   ```bash
   kubectl -n register-id get secret register-id -o jsonpath='{.data.FACE_LOGIN_REDEEM_SECRET}' | base64 -d
   ```

   Paste it only into this field. Do not post it anywhere.

## 4. Use the flow for register-id only

**Clients → register-id → Settings**. At the bottom, under **Authentication Flow Overrides**, set **Browser Flow** to `register id browser`. Select **Save**.

Do **not** change the realm's browser flow. Other MOSIP logins keep their own.

## 5. Add the `uin` mapper

**Clients → register-id → Mappers → Create**:

| Field | Value |
|---|---|
| Name | `uin` |
| Mapper Type | User Attribute |
| User Attribute | `uin` |
| Token Claim Name | `uin` |
| Claim JSON Type | String |
| Add to ID token, access token, userinfo | ON |

Without it, My ID cannot find the person's UIN.

## 6. Realm roles

**Roles**: make sure the realm roles `officer` and `admin` exist. Add any that are missing.

## 7. First admin

1. The first admin enrols at `https://register.sandboxkit.sandbox-a.dpi.ait.ac.th`. This creates their Keycloak user (username = UIN, no password).
2. **Users** → search the UIN → **Role Mappings** → assign realm role `admin`.

After that, the admin gives `officer` and `admin` to others on register-id's Admin page.

## 8. Test

1. **My ID**: Keycloak opens the face page. After the face check you are back on My ID.
2. **Staff**, with the admin's UIN: the Admin page opens.
3. If the face check passes but login fails, Keycloak could not reach `http://register-id.register-id`, or `redeemSecret` does not match. Follow [Find Register ID Error Logs](https://github.com/mosip-asia/sandbox-kit/wiki/Find-Register-ID-Error-Logs) and look for `/api/login/code/redeem`.

## When to do this again

- **New sandbox:** all steps; it has a new Keycloak.
- **Keycloak restart:** step 2 only.
- **register-id `remove`, then deploy:** steps 4 and 5; `remove` deletes the `register-id` client.
- **Normal register-id update** (new digest only): nothing.
