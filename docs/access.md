# Access

Who can call each HTTP route. The role sets live in `src/register_id/access.py`. A route that names one of those sets accepts only those roles.

There is no `custodian` role. A token or session that still presents that name is rejected.

## How a caller is recognized

Staff and operator routes accept any one of these. The first match wins.

| Caller | How they prove it | Role | Actor written to the audit log |
|---|---|---|---|
| Desk session | HttpOnly cookie set by `GET /api/desk/login/callback` | Keycloak realm role `officer` or `admin`. If both are present, the session is `admin`. | The Keycloak email, or `preferred_username` when email is absent |
| Staff bearer (old) | `Authorization: Bearer` matching a token in the old Redis staff directory. The page no longer issues these; removal is a Phase 8 cleanup. | The directory role, `officer` or `admin` | The member email |
| Operator token | `Authorization: Bearer` matching `REGISTER_ID_OPERATOR_TOKEN` | `REGISTER_ID_OPERATOR_ROLE`: `reader`, `officer`, or `admin` | The role name itself |

A missing or unknown bearer, and a desk cookie that does not resolve, is 401. A known caller whose role is outside the route's set is 403. An empty `REGISTER_ID_OPERATOR_TOKEN` denies the bearer path. The role name is lowercased. `reader` cannot be stored in the staff directory and cannot sign in through the desk callback.

A Keycloak realm role named `citizen` does not open the desk. The callback rejects it and does not set the desk cookie.

## Roles

**`reader`** can search and read. This role exists only on the shared operator token.

**`officer`** can do desk work: everything a reader can do, plus correct a record, turn login on or off, lock or unlock a UIN, and work the report queue.

**`admin`** can do everything an officer can do, plus remove a saved face, list every identity check, and give or take the `officer` and `admin` Keycloak roles by ID number.

The portal follows the same split. `/staff` is the single sign-in. After the session is known, an officer continues to `/desk` and an admin continues to `/admin`. `/desk` is open to `officer` and `admin`. Correct and lock controls need `officer` or `admin`. Removing a face, and the whole `/admin` page, need `admin`.

Writes that change a person or the directory require a reason of 3 to 200 characters.

| Set | Roles | What it allows |
|---|---|---|
| `VIEW_ROLES` | reader, officer, admin | Search, read one person, read that person's checks, read the audit trail, read the desk session |
| `CORRECT_ROLES` | officer, admin | Correct name and email, turn login on or off |
| `OFFICER_ROLES` | officer, admin | Lock or unlock a UIN, list reports, open a report, mark a report checked |
| `ADMIN_ROLES` | admin | Remove a face, list every identity check, list, add, and remove staff, change a staff role |

## Staff and operator routes

Reads omit face bytes, embeddings, and CBEFF.

| Method and path | Roles | What it does |
|---|---|---|
| `GET /api/citizens` | reader, officer, admin | Recent identities. On the real IDRepo (no list call) these are the 50 newest UINs enrolled through this app, from the permanent enrol log. `q` matches UIN, name, or email, and a miss is tried as an exact UIN. |
| `GET /api/citizens/{uin}` | reader, officer, admin | Name, email, status, login flag (from Keycloak), lock flag. |
| `GET /api/citizens/{uin}/checks` | reader, officer, admin | Authenticate events for that UIN. |
| `GET /api/audit` | reader, officer, admin | Audit rows. Optional filters: `uin`, `appCode`, `sessionId`, `date` (`YYYY-MM-DD`), `limit`. |
| `GET /api/desk/session` | reader, officer, admin | `{ role, actor }` for the desk cookie or bearer. |
| `POST /api/citizens/{uin}/demographics` | officer, admin | Set name and email. Body includes `reason`. |
| `POST /api/citizens/{uin}/login-disabled` | officer, admin | Turn the Keycloak login on or off (the real IDRepo has no login field). Body includes `reason`. 409 for your own UIN. Only an admin may change an officer's or admin's login (403). |
| `POST /api/citizens/{uin}/lock` | officer, admin | Lock or unlock the UIN. Body includes `reason`. |
| `GET /api/reports` | officer, admin | "Not me" reports, oldest first. |
| `POST /api/reports/{check_id}/open` | officer, admin | Record that this check was opened. |
| `POST /api/reports/{check_id}/checked` | officer, admin | Record a review note. Body includes `reason`. |
| `POST /api/citizens/{uin}/delete-face` | admin | Replace the saved face with a blank image and no match vectors (the real IDRepo has no biometric delete). Body includes `reason`. 409 for your own UIN. |
| `GET /api/checks` | admin | Authenticate events for every citizen. `limit` is 1 to 500, default 100. |
| `GET /api/staff` | admin | Keycloak users whose username is their UIN and who hold `officer` or `admin`: `uin`, `name`, `role`. 503 when Keycloak cannot be asked. |
| `POST /api/staff` | admin | Body `uin`, `role`, `reason`. Gives that realm role and removes the other. 404 when the UIN has no enabled login user. 409 for your own UIN. |
| `POST /api/staff/{uin}/role` | admin | Switch between `officer` and `admin`. Body includes `reason`. 409 for your own UIN. |
| `DELETE /api/staff/{uin}` | admin | Take both roles away; the person stays a citizen. Body includes `reason`. 409 for your own UIN. |

## Citizen

A citizen is not a staff role. Two separate proofs exist, and neither one can call a staff route.

The UIN and face login below is on `dev-feat/face-login-kc16`. It is not merged into `dev`. A Keycloak 16.1.1 provider replaces the password for both register-id callbacks: citizens (`/api/login/callback`) and staff (`/api/desk/login/callback`). Officers and admins are citizens with a realm role; they sign in from Staff with ID number + face, and the desk session actor is their UIN. Other clients in the realm keep their own login. The root is the Keycloak admin console (realm `master`), which gives the first `admin` role.

### Keycloak login

`GET /api/login/start` sends the browser to Keycloak. `GET /api/login/callback` stores a session id in an HttpOnly cookie. The JSON body is `authenticated`, `subject`, and `uin` when the token carried a UIN. It does not return a Keycloak access token.

| Method and path | Who | What it does |
|---|---|---|
| `GET /api/login/session` | The citizen cookie | `{ subject, uin? }`. 401 when the cookie is missing or expired. |
| `POST /api/login/logout` | Anyone | Deletes that session and clears the cookie. |
| `GET /api/login/face/target` | None | `{ ok: true }` when `return` is this realm's Keycloak login action on `KEYCLOAK_PUBLIC_URL`. Anything else is 400. |
| `POST /api/login/face` | The caller supplies the UIN, a face sample, and the Keycloak attempt | Same comparison as `POST /api/authenticate`. `loginCode` is returned only when the face was compared and matched, the UIN is not locked, and login is not disabled. The code is not the activity grant. |
| `POST /api/login/code/redeem` | Header `X-Register-Id-Face-Login` matching `FACE_LOGIN_REDEEM_SECRET` | Consumes that one-time code for that attempt and UIN. Success is `{ username }` for an enabled Keycloak user whose username is the UIN. Officers and admins are accepted too. A wrong secret, a replay, an expired code, and an unknown, disabled, or email-named user are the same 401. |

That cookie does not authorize `/api/citizens`, `/api/me/activity`, the desk, or any other route. The login code does not either. A browser that accepts HTML is redirected from `GET /api/login/callback` to `/id` or `/login` (the page the login started from) after the cookie is set. `GET /api/me` reads that cookie for the citizen's own record on My ID.

### Activity grant

A face match returns `activityToken`. The grant lasts 12 hours, is bound to one UIN, and only its hash is stored. It is issued only when `POST /api/authenticate` has compared a face and the face matched. Enrolment does not return one. A failed check, a check that did not compare a face, an unknown UIN, and a locked UIN do not. My activity is closed without that grant.

Pytest locks that boundary. Do not delete those assertions. The list is in [`working-tree.md`](working-tree.md) under "One registration number, one person."

Send it as `Authorization: Bearer`. It is not the operator token and not the login cookie.

| Method and path | Who | What it does |
|---|---|---|
| `GET /api/me/activity` | The grant for that UIN | That person's visible events: authenticate rows, a successful enrol, and their own "not me" reports. Network addresses stay off this view. |
| `POST /api/me/activity/{check_id}/not-me` | The grant for that UIN | Report one authenticate check. The check must belong to the same UIN. Any other check is 404. Optional `detail` is trimmed to 200 characters. |

The same bearer is 401 on `GET /api/citizens` and `GET /api/desk/session`.

## Open routes

These do not check a role. Enrolment and password setup still require a single-use ticket.

| Method and path | Extra proof | What it does |
|---|---|---|
| `GET /health` | None | Process is serving. |
| `GET /ready` | None | Redis and configuration. Does not call IDRepo. |
| `POST /api/enroll/ticket` | None | Issues the enrolment ticket. |
| `POST /api/liveness/challenge` | None | Single-use liveness challenge. |
| `POST /api/sweep/challenge` | None | Single-use head-sweep challenge. |
| `POST /api/face/challenge` | None | Single-use face challenge. |
| `POST /api/checkLiveness` | None | Evaluates a liveness submission. |
| `POST /api/attempts` | None | Records a camera or enrol failure that happened before a UIN existed. |
| `POST /api/applications` | None | Saves a draft application. It does not enrol or write IDRepo. |
| `POST /api/enroll` | Header `X-Enroll-Ticket` | Allocates the UIN and stores the identity. A used ticket is 409. The hourly cap is per ticket. The response includes `credentialTicket` and does not include `activityToken`. |
| `POST /api/credentials` | Body `credentialTicket` from that enrolment, for that UIN | Sets the Keycloak password. The password is not stored in IDRepo. |
| `POST /api/prove/lookup` | Body `uin` | Whether that registration number is in the registry. An unknown number returns `found: false` and the citizen not-found sentence. No name, email, or face, and no face check is recorded. |
| `POST /api/authenticate` | The caller supplies the UIN and a face sample | 1:1 check. A locked UIN is 423. `activityToken` is returned only when the face matched. |
| `GET /api/login/start` | None | Redirect to citizen Keycloak login. |
| `GET /api/login/callback` | Keycloak `code` and `state` | Sets the citizen session cookie. A browser is sent to `/login`. |
| `GET /api/login/face/target` | Query `return` | Checks the Keycloak action URL before the browser posts the login code. |
| `POST /api/login/face` | UIN, face sample, and Keycloak attempt | Issues `loginCode` only after a compared face match. |
| `POST /api/login/code/redeem` | `X-Register-Id-Face-Login` and the one-time code | Keycloak asks whether that code is still good. |
| `GET /api/desk/login/start` | `return_to` is `/staff`, `/desk`, or `/admin`. Omitted or unknown is `/staff` | Redirect to staff Keycloak login. The portal uses `/staff`. |
| `GET /api/desk/login/callback` | Keycloak `code` and `state`, and realm role `officer` or `admin` | Sets the desk cookie and redirects to `/staff`, `/desk`, or `/admin`. |
| `POST /api/desk/logout` | Optional `return_to` of `/staff`, `/desk`, or `/admin` | Deletes the desk session, clears the desk cookie, and returns a Keycloak logout URL. Keycloak sends the browser back to the desk login callback, which is already registered on the client. The portal returns to `/staff`. |

`GET /`, `GET /lab`, `GET /example/{id}`, and the portal paths serve HTML. They do not read or change an identity.

The app's Keycloak service account (`manage-users`, `view-users`) gives and takes these roles. It cannot read `/roles/{name}/users`, so `GET /api/staff` reads each login user's realm role mappings. A role change reaches the person's staff session at their next login: the desk session keeps the role it was given at login until it ends.
