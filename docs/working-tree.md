# Feature commits on `dev`

## Face login is not on `dev`

Replacing the citizen password with a UIN and a face check is a large change, so it stays on its own branch, `dev-feat/face-login`. That branch is not merged into `dev`, `stg`, or `main`. Officers on `dev` still sign in with the Keycloak password. The one-time login code, the face page at `/login/face`, and the Keycloak provider in `keycloak/face-login/` exist only on `dev-feat/face-login`.

These commits were rebased onto `origin/dev` (`8fb1efb`, skip-blink and the relaxed EAR limits) and fast-forwarded onto `dev`.

| Commit | Feat |
|---|---|
| `docs(branding)` | AIT color, type, and logo rules in `branding/`. Reference only. The web UI does not use them yet. |
| `chore(scripts)` | `scripts/web-local.sh`, `web-docker.sh`, `web-docker-restart.sh`, `web-reload.sh`. |
| `docs` | Current enroll and verify diagram in `docs/diagrams/`. Compile `current-system.tex` with `lualatex` from that directory. |
| `feat(embedder)` | Hash a JPEG into a 128-D unit vector. Same bytes match. Different bytes fall past the `0.50` distance. This does not recognize a face. |
| `feat(matcher)` | `match_gallery()` scores a probe by the closest stored vector. |
| `feat(idrepo)` | `citizen_identity` keeps the person, the image, and CBEFF. Match vectors go to `mosip_ida.face_template`. The server builds the frontal template. Authentication at this commit still does a 1:1 distance check against that template. |
| `feat(api)` | `POST /api/enroll` takes no password. Enrol makes the Keycloak user (username = UIN, no password); login is ID number + face. `POST /api/credentials` was removed in Phase 8. |
| `feat(sweep)` | Verification is five poses, left shoulder to right, bound to a 90-second single-use challenge. Blinks stay on the page as diagnostics. **Skip Blink** records a blink override and does not replace the sweep. A pass means the challenge was valid, the client yaw labels step left to right, and the five images are distinct. Yaw is not measured from the pixels. `isFaceMatch` and `livenessPassed` stay false. |

The separate EAR-threshold commit was dropped on rebase. `8fb1efb` already uses a minimum EAR under `0.25`, a delta of at least `0.04`, and `bypassLiveness`.

## Citizen portal and registry gates

`feat: serve the citizen portal and keep identity claims bounded` is on `dev`. `dev-local` carried the work and was fast-forwarded. It is not a release branch and was not pushed.

### Citizen portal

`web/` is a Vite, React, and TanStack Router app, installed with pnpm. The image builds it in a Node stage and copies `web/dist` into the runner. FastAPI serves that build at `/` when `web/dist/index.html` exists. `/lab` remains the Jinja test page. `/example/{id}` is unchanged for the smoke test.

The portal is a desktop page: institute name, then register-id, then a step rail, a task column, and a side note. Under 800px the rail hides and the step line shows above the title. Type and color come from `branding/tokens.css`. Lime is only the top rule on the success panel after enrollment stores a number. There is no logo file in the repo, so the header is type only.

Enrollment order is consent, details, face-check instructions, camera, photo, review, then create. Later enrollment routes send the browser back when consent or the detail fields are missing. Gender, date of birth, and the research option stay in `sessionStorage`. The enroll request sends UIN, name, email, photo, and consent.

The ready screen shows the number only after `POST /api/enroll` succeeds. A typed UIN is not treated as enrolled. A face check shows the server message on the same page when the server did not compare a face, and it does not spend an attempt for that result. `/prove/verified` renders only after `isFaceMatch` is true, and that flag is dropped on reload. `jwtToken` stays null. The portal does not start `/api/login/start`. Confirmation mail, the ID card, and the QR upload are described in the section below.

### Registry behavior

- Shared challenges for the sweep and the liveness nonce are single-use. They use Redis when `REDIS_URL` is set, and they fail closed when that URL is set and Redis is down.
- Enroll requires consent: accepted, a purpose, a time, and `eng` or `tha`. The audit line keeps the language, the time, and a short purpose. The identity row does not store the consent object.
- The hash embedder sets `CAN_IDENTIFY_FACE` false. A hash-only enrol is a draft and does not build or send CBEFF. CBEFF is sent only when the face-api path passes the biometric policy. `isFaceMatch` and `livenessPassed` on authenticate stay false with this engine. The server does not copy client yaw into a measured yaw.
- Enrol makes the Keycloak login user. A Keycloak failure does not fail the enrolment; the response says `loginReady: false`. Provisioning does not set `individualBiometrics`.
- Staff and operator routes use `reader`, `officer`, or `admin`. The full route list is [`access.md`](access.md). An empty operator token is 401. Reads omit face bytes.
- Audit records enroll, authenticate, and operator actions. It drops passwords, face images, embeddings, CBEFF, and tokens. The log is the Redis list `register-id:audit`, or `LOG_DIR/audit.jsonl` when Redis is unset.
- `GET /api/login/start` begins authorization-code PKCE. The callback stores the token in an HttpOnly cookie. Session and logout do not return that token to the page. The Jinja lab and the portal do not call this route.

Compose passes the OIDC client settings, the cookie flag, and the operator token from `.env`. Copy `.env.example` to `.env` before the next `docker compose up`. An empty operator token denies the operator routes.

## Browser face match

`feat: match portal face scans and record descriptor templates` adds a face match on the citizen portal. `/lab` is unchanged and still runs its own experiment. The hash embedder is unchanged and still cannot identify a face.

### What the browser does

The portal loads `@vladmandic/face-api` 1.7.15 only when a scan starts. Weights are copied from the package into `web/public/models/` at build time and served at `/models/`. The nets are SSD MobileNet (detection), the 68-point landmark model, and the 128-D recognition model. About 12 MB the first time.

The scan asks for one face in the oval, then a slow turn from the person's left to their right, then a look back at the camera. It keeps one yaw sample in each of five sectors (`far-left`, `left`, `front`, `right`, `far-right`). Enrollment keeps three descriptors from the frontal frames. A check keeps two and sends their element-wise mean as the probe. A JPEG of the most frontal frame is the stored photo.

A blink is not required. The landmark model was not reliable enough to count one. `requiredBlinks` on the face challenge is `0`, and the scan skips that step. The head sweep is the liveness check. The server does not measure the turn from the pixels. It accepts the browser's five yaw numbers when they step left to right by at least `0.08` and the far-left to far-right span is at least `0.50`.

### What the server does

`POST /api/face/challenge` with `{"purpose": "enroll"}` or `"check"` returns a single-use id. Enroll challenges last 600 seconds. Check challenges last 120. The id is stored in the same challenge store as the sweep: Redis when `REDIS_URL` is set, memory otherwise.

`POST /api/enroll` still requires the photo and consent. With `faceDescriptors` and `liveness` together, it checks the challenge, the sweep, and that the frames are within Euclidean `0.6` of each other. It then stores one `face-api-128` template per descriptor, all with sector `front`, plus the existing hash template of the JPEG. That face-api path posts a CBEFF document as `individualBiometrics` and `recordStatus` is `biometric` only when it passes the biometric policy. The response says liveness was reported by the browser. Sending only one of the two new fields is a 422, and nothing is stored. Without descriptors, enroll stays the old hash draft, does not build or send CBEFF, and `isFaceMatch` stays false.

`POST /api/authenticate` with `probeDescriptor` and `liveness` compares the probe with stored `face-api-128` rows. `isFaceMatch` is true when the closest Euclidean distance is under `0.5`. `compared` is false when the sweep was rejected or the ID has no browser template. A mismatch spends an attempt in the portal. A rejected sweep does not. `jwtToken` stays null. Descriptors are not written to audit, operator reads, or responses.

There is no duplicate-face search across the registry. Listing identities is capped, and templates are fetched one UIN at a time. Re-enrolling the same UIN replaces that UIN's template rows.

### Database

Only `mosip_ida.face_template` changes. `mosip_idrepo.citizen_identity` is unchanged.

The old key was `(uin, sector)`, so a person could have one row per pose. The portal stores several frontal descriptors plus one hash row, and those rows would collide.

`db/init-idrepo.sql` now creates:

| Column | Type | Notes |
|---|---|---|
| `uin` | `VARCHAR(32)` | Not unique on its own |
| `sector` | `VARCHAR(16)` | `front` for every portal descriptor and the hash row |
| `slot` | `INTEGER NOT NULL DEFAULT 0` | Position in the list saved for that UIN |
| `engine` | `VARCHAR(32)` NULL | `face-api-128` or `hash`. NULL on rows written before engines were recorded |
| `embedding` | `TEXT` | JSON list of 128 floats |
| `created_at` | `TIMESTAMP` | Default `CURRENT_TIMESTAMP` |

Primary key: `(uin, sector, slot)`.

A fresh Postgres volume runs `db/init-idrepo.sql` once. A volume created by the old script does not run it again. The mock IDRepo applies the same change on startup:

- Postgres: `ADD COLUMN IF NOT EXISTS slot` and `engine`, drop the old primary key, add `PRIMARY KEY (uin, sector, slot)`. Existing rows stay. Their `slot` becomes `0` and `engine` stays null.
- SQLite fallback: rename `face_template` to `face_template_legacy`, create the new table, copy each old row with `slot` `0` and `engine` NULL, then drop the legacy table.

Saving templates for a UIN deletes that UIN's rows and inserts the new list. Slot `0` is the first descriptor. The hash row is another slot with sector `front`. Reads order by `sector`, then `slot`. A row with no engine is returned without an `engine` field, so older exact-match checks still hold.

## Registration QR, ID card, and confirmation mail

This is the work after `b9685f0`. It does not change `citizen_identity` or `face_template`. The face match, the head sweep, and the hash embedder are unchanged.

### What the portal shows

Enrollment is eight steps on the rail: Start, Consent, Details, Face check, Camera, Photo, Review, ID. Prove is four: Service, Your ID, Face check, Result. Help, paused, and fix stay off the rail. Review is a link only while a photo and a scan are still in the page. After create clears them, Review is plain text. The register-id lockup links home. `design.md` is the visual lock for this shell: AIT colors from `branding/tokens.css`, Metropolis and Lato, 4px radius, 160ms ease-out, and one primary action per screen. Lime stays the top rule on the success panel. Motion tokens `--rid-ease-out` and `--rid-dur` are in `branding/tokens.css`.

Errors use `role="alert"`. Waiting states use `role="status"`. The face scanner does the same. Copy of the registration number is a button that reads Copied or Copy failed. Clearing this browser is the shared-machine section below. Details and the fix screen refuse an email that has no name, `@`, and domain. Review will not continue without a scan, name, gender, date of birth, and email. The camera step says Continue. Verified no longer prints the distance. Unmatched says how many attempts remain.

Create always calls `GET /api/idgenerator/uin`. A number typed on the prove screen is not reused. That number can be shorter than four characters, and `EnrollRequest.uin` rejects it with `String should have at least 4 characters`. The page names the field when a 422 returns a list of errors.

### ID card

After enroll succeeds, Ready draws a 1600×800 PNG. My ID draws that same PNG for the signed-in citizen, from the record `GET /api/me` reads in the registry. The left side is the name, the date of birth (`10 December 1815` from `YYYY-MM-DD`), and the registration number. The right side is a QR code whose payload is that number and nothing else. **Save ID card** downloads that PNG. The picture is drawn in the browser (`web/src/drawIdCard.ts`). It is not stored in IDRepo.

My ID needs a login with ID number + face. With no citizen session the page opens `/api/login/start?return=/id`; Keycloak asks for the face every time (`prompt=login`), and the callback returns to `/id`. `GET /api/me` takes the UIN from the server session only, never from the request, and returns every schema 0.1 field stored for it, with no face image or match vector. The page shows the card and those fields, **Use this ID**, and **Log out**. An account with no UIN (staff) sees "This account has no ID number." A UIN the registry does not have shows "No ID with that number." Enrol makes the Keycloak user for this login (username = UIN, attribute `uin`, no email, no password) and returns `loginReady`; a Keycloak failure does not fail the enrolment.

The save control is the filled primary under the picture, the same width as the card, with a download icon. The caption stays centered above it. The button stays disabled until the picture has been drawn. The download itself is unchanged: `register-id-<uin>.png`.

### Shared machine

The portal is meant to be opened on a machine several people use in turn. A visit lives in this tab only. `sessionStorage` key `register-id-flow` holds the form, the photo, and the registration number. `register-id-activity` holds the bearer token for My activity, and `register-id-activity-uin` is the registration number that token belongs to. A token without that number is dropped. None of these keys is `localStorage`. Closing the tab drops them. Leaving the tab open does not.

**Clear this browser for the next person** asks once, then **Yes, clear this browser**. That removes both keys, resets the in-memory visit, and replaces the page with the start screen. It does not call staff logout, so a desk session cookie stays. It does not delete the ID on the server. It cannot delete a PNG already saved in Downloads. The panel says both of those.

The same panel is the main action on the verified screen and when a face check or an unmatched result has no attempts left. While attempts remain, **Try again** stays the step action and the panel sits under it. On My ID the panel sits under the card when one is shown, after **Save ID card**, and **Use this ID** stays the step action below it. With no card the panel sits under the empty state. Other citizen pages show a bar when the tab still holds a visit or an activity token. Desk and admin do not show that bar.

Going back after a clear does not restore the visit. The flow listens for a restored page (`pageshow` with `persisted`) and, when both keys are gone, drops the in-memory state. My activity does the same, and it ignores an activity response that arrives after the token is gone. A back navigation before a clear keeps the visit, including a verified result that was never written to storage.

### Verification upload

On **Check your face matches your ID** (`/prove/id`), **Continue** asks `POST /api/prove/lookup` before it leaves the page. An unknown number stays there with "No ID with that number." A lookup that fails stays there with "The ID could not be checked. Try again." Neither opens the camera, and no face check is recorded. A number the registry has continues to the face check. That page asks the same lookup before it requests a challenge, so opening the face-check address with an unknown number still does not start the camera. After a scan, a registry miss is still "No ID with that number."

**Upload QR code** reads an image with `jsqr`. A registration number is 8–16 digits, with optional hyphen groups. A match fills the ID field. The person can still type the number. The QR only chooses which record is compared. The same lookup runs when they continue.

The packages are `qrcode` 1.5.4 and `jsqr` 1.4.0, in `web/package.json`.

### Confirmation email

`POST /api/enroll` sends mail after the IDRepo write, on both the descriptor path and the hash draft path. A mail failure does not roll the write back. The response adds `emailSent` and `emailStatus`. The audit line appends the mail detail and stays within 240 characters. The card image is not written to the audit log, the identity row, or application logs.

SMTP comes from `EMAIL_PROVIDER`, `EMAIL_FROM`, and `EMAIL_PASSWORD`. An empty provider skips sending. The only provider is `gmail`: `smtp.gmail.com`, port 587, STARTTLS. `EMAIL_PASSWORD` is a Gmail app password. Compose maps the three variables from `.env`. `.env.example` lists them empty. `tests/conftest.py` deletes them for every test so a developer `.env` cannot send mail during pytest. Tests that need SMTP set the variables themselves.

Every message that is actually sent is `multipart/alternative`: plain text plus HTML. The HTML is a single 560px table, white background, green heading `#3f6433`, ink `#24321e`, no remote images and no remote CSS. The plain part and the HTML part both contain the registration number. Both also contain a QR code of that number, generated on the server with `segno` (`segno>=1.6.6`). The QR is a PNG, `Content-ID: <uin-qr>`, `Content-Disposition: inline`, and the HTML refers to `cid:uin-qr`. The payload is the UIN alone. Error correction is H. The symbol is not a micro QR.

The create screen has an unchecked box, **Email the ID card to {address}**. When it is ticked, the browser draws the card and sends `emailIdCard: true` plus `idCardImage` as a `data:image/png;base64,` URL. The server keeps the PNG only when it is a real PNG of at most 2,000,000 bytes. A missing, non-PNG, or oversized image does not 422 the enroll. The mail still goes out, with the UIN QR and without the card. When the PNG is accepted it is a second inline image, `Content-ID: <id-card>`, `cid:id-card`. `emailIdCard: false` drops `idCardImage` even if the client sent one. The face photo is never attached.

`emailSent` is false when SMTP is unset or delivery fails. The ready screen then tells the person to keep the number, or to save the card on the page if they had asked for it.

## Issued ID details stay locked

After `POST /api/enroll` succeeds and the response carries a UIN, the citizen session locks the details that were submitted. The ID card is on screen, and those details stay as issued. Who may change them later is not decided yet. The edit controls stay in the portal and do nothing until that role exists.

The lock is `detailsLocked` on the flow in `sessionStorage` (`web/src/flow.tsx`). It turns on when an update leaves `enrolled` set and the UIN non-empty. A page cannot clear the flag through `flow.update`. Reloading a session that already has `enrolled` and a UIN turns the flag on again.

What stays visible and does nothing:

- **Update details** on My ID and My activity (`UpdateDetailsControl` in `web/src/ui.tsx`). The button is disabled, and the page says "These details are locked after your ID is issued."
- **Edit** on each review row. The control remains, and it is disabled.
- The progress rail no longer opens Details, Address, or Review.

Direct visits to `/enroll/details`, `/enroll/address`, and `/enroll/fix/$field` go back to `/id`.

`flow.update` drops writes to the demographic fields: full name, date of birth, gender, email, phone, reference ID number, and every address line. Once an ID is issued, a later update cannot replace that UIN. Typing a different number on the prove screen stores it in `proveUin` and does not open the forms again. It does not replace the issued UIN, so the issued card keeps the issued name and number. **Use this ID** copies the issued number into `proveUin`. Changing that number drops the activity grant and the previous face-check result. The face check compares `proveUin` only. A failed face check does not return a grant and clears any grant this tab was holding, so My activity is not requested. My activity shows the issued name only when the grant is for that issued UIN.

Before an ID is issued, details, address, review Edit, the fix screen, and the progress rail work as before. Ready still submits while the lock is off. The successful response is what turns it on. A UIN typed only for a face check, with `enrolled` still false, is not an issued ID, so **Update details** still opens the form.

**Clear this browser** calls `reset()`, drops the session, and a new enrollment in that browser can edit details again. The registry record is unchanged.

This is the citizen session only. Officer corrections on the desk still use `POST /api/citizens/{uin}/demographics`. That route is unchanged.

## One registration number, one person

Activity is a login for one registration number. The portal shows that person's card and that person's checks, and it does not show them for a number that was only typed or only failed a face check.

`proveUin` in `web/src/flow.tsx` is the number on **Check your face matches your ID**. `uin` is the number this session was issued. **Use this ID** copies the issued number into `proveUin`. Changing the typed number does not replace the issued number, the issued name, or the card. It drops the previous face-check result. It does not touch the My ID login or its activity grant. The face check compares `proveUin` only. A response that arrives after the number has changed is ignored.

`POST /api/enroll` does not return `activityToken`. `POST /api/authenticate` returns one only when a face was compared and matched (`isFaceMatch` and `compared`). The browser stores that token in `register-id-activity` and the number it belongs to in `register-id-activity-uin`. A token without the number is dropped and is not sent. A failed check clears both, so My activity is not requested. The header My ID link always opens My ID, which asks for a login first. Log in also returns to My ID. My activity, the verified screen, and the card page show the issued name only when the grant is for the issued number. A report for any other number is not rendered.

`IDRepoClient.find_identity` resolves a lookup or a face check to one stored record. Spaces are ignored. A hyphenated grouping finds the digit form of that same number. A record whose own digits differ is not returned. The face check then uses the stored key, so the template and the grant cannot belong to a different number. My ID draws the issued card when that lookup finds the number, and also when the lookup cannot be completed. It does not draw the card when the registry says the number is absent. An enrol response with no registration number does not mark the session enrolled.

These pytest assertions are the guard for that boundary. Keep them. Deleting one re-opens a way for the site to show the wrong person's checks, or to treat a failed proof as a login.

| Test | What it locks |
|---|---|
| `test_grouped_registration_number_matches_the_stored_record` in `face_descriptor_test.py` | `8123-456-790` is the stored `8123456790`. The grant and `citizen.uin` are that stored number. |
| `test_prove_lookup_rejects_an_unknown_uin_before_a_face_check` in `face_descriptor_test.py` | `8123-456-789` finds `8123456789`. `8123-456-780` does not. An unknown number is `found: false` and does not start a face check. |
| `test_authenticate_different_face_does_not_match`, `test_authenticate_replayed_challenge_is_rejected`, `test_authenticate_hash_only_identity_asks_to_enroll_again`, and `test_image_path_still_never_matches_a_descriptor_identity` in `face_descriptor_test.py` | A mismatch, a replayed challenge, a record with no browser template, and the sweep path return no `activityToken`. |
| `_enroll` in `face_descriptor_test.py` and `staff_flow_test.py`, and `_enroll_descriptor` in `staff_flow_test.py` and `action_log_api_test.py` | A successful enrol response has no `activityToken`. |
| `test_citizen_activity_token_can_dispute_only_their_check` in `staff_flow_test.py` | A failed check has no token. `GET /api/me/activity` without a grant is 401. A matched grant is 401 on `/api/citizens` and on `/api/desk/session`, and 404 on another person's "not me" report. |
| `test_match_failures_ask_was_this_you_only_at_three_tries` in `action_log_api_test.py` | One, two, and three failed checks return no token. The try count and "visit the office" are readable only with a token from a later face match. |
| `test_authenticate_writes_a_permanent_check_without_the_descriptor` in `staff_flow_test.py` | The plaintext activity token is not written into the audit log. |

## Staff and operator roles

`6752a6f` removes `custodian`. Callers are `reader`, `officer`, or `admin`. Who can call each route is [`access.md`](access.md).

`reader` exists only as `REGISTER_ID_OPERATOR_ROLE` on the shared operator token. It can search, open a person, read that person's checks, and read the audit trail. Those reads omit face bytes.

`officer` can do that reading. An officer can also correct a name and email, turn login on or off, lock or unlock a UIN, and work the report queue. The desk shows those forms for an officer session.

`admin` can do everything an officer can do, and everything `custodian` could do: remove a saved face, list every identity check, and add, remove, or change staff. `REGISTER_ID_OPERATOR_ROLE=admin` is that same admin. The value is lowercased, so `Admin` is accepted. `test_admin_operator_token_updates_disables_and_deletes` covers a name correction, a login change, and face removal with that token. A token whose role is still `custodian` is rejected with 403.

On the desk, search is open to any signed-in staff session. Face removal stays on `admin`. The header has one Staff link. `/staff` signs in, then opens `/desk` for an officer and `/admin` for an admin. Local Keycloak 16.1.1, the same version as the Kit, serves that login at `http://localhost:8080/auth/realms/mosip`. Its data stays in the `keycloak_data` volume. Without that volume the same URL returns `Realm does not exist`. The Admin page gives `officer` or `admin` as a Keycloak realm role by ID number (`/api/staff`). The old Redis staff directory and its bearer tokens were removed in Phase 8; staff sign in only with ID number + face. `reader` was left out on purpose. Putting it there is a small allowlist change, and the same pair is also fixed in `models.py` (`Literal["officer", "admin"]`), the admin role dropdown, and `oidc.py`. A desk sign-in would also need a `reader` realm role, which the Kit creates outside this chart. `VIEW_ROLES` already includes `reader`, so that follow-up does not add a new permission set.

`helm/register-id/templates/deployment.yaml` still copies `operatorRole` into `REGISTER_ID_OPERATOR_ROLE` and does not check the string. The comment in `values.yaml` names `reader`, `officer`, and `admin`. The Sandbox Kit keeps its own copy of the chart. A Kit deploy that still sets `custodian` gets 403 until that value is `admin`.
