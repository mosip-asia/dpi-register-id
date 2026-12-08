<div align="center">

# 🪪 register-id

**DPI Citizen Registration Gateway & Zero-Hardware Onboarding Portal**  
*Part of the MOSIP Asia Digital Public Infrastructure (DPI) Suite — Agency A: National Identity Authority (`register.<domain>`)*

[![CI & Docker Build](https://github.com/mosip-asia/dpi-register-id/actions/workflows/ci.yml/badge.svg)](https://github.com/mosip-asia/dpi-register-id/actions/workflows/ci.yml)
[![Deployment](https://github.com/mosip-asia/dpi-register-id/actions/workflows/cd.yml/badge.svg)](https://github.com/mosip-asia/dpi-register-id/actions/workflows/cd.yml)
[![Python Version](https://img.shields.io/badge/python-3.13%2B-3776AB.svg?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136%2B-009688.svg?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Package Manager: uv](https://img.shields.io/badge/package%20manager-uv-DE5FE9.svg?style=flat&logo=astral&logoColor=white)](https://github.com/astral-sh/uv)
[![Container: GHCR](https://img.shields.io/badge/registry-GHCR-2496ED.svg?style=flat&logo=docker&logoColor=white)](https://github.com/mosip-asia/dpi-register-id/pkgs/container/dpi-register-id)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg?style=flat)](LICENSE)

</div>

---

## 📌 Overview & Architectural Context

`register-id` serves as the **Citizen Registration Gateway** (`https://register.<domain>`) in the MOSIP Asia Digital Public Infrastructure (DPI) architecture. It enables remote, zero-hardware citizen enrollment directly from standard web browsers. The Sandbox Kit routes one label under the environment domain, so the host is `register.<domain>`.

### The Problem
Upstream MOSIP traditionally requires citizens to enroll in person at physical registration centers using an 800 MB Java desktop application (`mosip/registration-client`) connected to proprietary L0/L1 SBI USB biometric scanners ($500+ each) and processed through 17 batch packet decryption pods (`regproc-*`).

### The Solution: Zero-Hardware Browser Onboarding
`register-id` replaces the desktop registration barrier with a lightweight, browser-based onboarding flow:

```mermaid
flowchart TD
    Citizen["👤 Citizen / Student<br/>(Standard Webcam & Browser)"] -->|"1. Live Webcam Capture"| Viewfinder["Browser Viewfinder (HTML5)<br/>Blink Liveness PAD (ISO 30107-3)"]
    Viewfinder -->|"2. Validated JPEG Frame"| Gateway["register-id Backend<br/>(FastAPI)"]
    Gateway -->|"3. CBEFF only if face-api passes policy"| CBEFF["ISO 19794-5 (FAC) Serializer<br/>inside ISO 19785-3 CBEFF XML"]
    Gateway -->|"4. POST /idrepository/v1/identity"| IDRepo["MOSIP IDRepo (Allocates UIN)"]
    Gateway -->|"5. Separate credential call"| Keycloak["Keycloak IAM (mosip realm)"]
```

### Key Architectural Principles
* **Zero Hardware Barrier:** Works in any modern HTML5/WebRTC-compliant browser without proprietary fingerprint/iris/face capture hardware.
* **ISO 30107-3 Liveness (PAD):** Client-side presentation attack detection (active blink and motion challenge) to reject static photo, video replay, and deepfake injections.
* **ISO 19794-5 CBEFF Format:** CBEFF is sent only when the face-api path passes the biometric policy. A hash-only enrol is a draft and does not send CBEFF. When it is sent, the document encapsulates facial biometric records in standard ISO/IEC 19794-5 (`FAC\0` binary payload) within an ISO 19785-3 CBEFF XML envelope, ensuring 100% upstream interoperability with MOSIP `id-repository`, `id-authentication` (IDA), and the AI-BioSDK matcher.
* **Direct Substrate Seeding:** Directly interfaces with MOSIP IDRepo (`POST /idrepository/v1/identity`) using internal Keycloak service tokens (`mosip-idrepo-client`), bypassing heavy batch packet pipelines while maintaining exact schema parity.

---

## 🏛️ Mandated Standards & Lifecycle

1. **Branching Model**:
   - **`dev` (Default)**: Daily development and feature branches fork/merge here. Pushes do not auto-deploy.
   - **`stg`** and **`main`**: Promotion PRs (`bash scripts/release.sh pr stg` / `pr main`). A Kit environment is installed from the [deployment manual](docs/deployment-manual.md). Merging those branches still runs the legacy SSH host workflow described in [`docs/deployment.md`](docs/deployment.md).
   - Docker Compose is for local development. Staging and production are the Helm chart in [`helm/register-id`](helm/register-id). The Sandbox Kit owns ingress.
2. **Release & GHCR**: Releases are cut from `dev` using `bash scripts/release.sh vX.Y.Z`. Pushing the tag triggers CI tests, pushes the Docker image to GitHub Container Registry (`ghcr.io/mosip-asia/dpi-register-id`), and attaches `register-id-face-login.jar` + `.sha256` to the GitHub Release.
3. **Configuration**: Strictly one [`.env.example`](.env.example) template. Local setup is `cp .env.example .env`.
4. **Data Hygiene**: Never commit spreadsheets, database dumps, credentials, or raw PII. Enforced locally and in CI via `bash scripts/check-data-guard.sh`.

---

## 🚀 Quick Start

### 1. Setup Environment
```bash
# 1. Create local environment file from template
cp .env.example .env

# 2. Install dependencies with uv
uv sync
```
*(VS Code Dev Containers are also supported via `.devcontainer/`)*.

### 2. Run with Docker Compose

Docker Compose is for local development. Staging and production use the Helm chart in [`helm/register-id`](helm/register-id). The Sandbox Kit owns ingress.

#### Option A: Lightweight Mock MOSIP (Default, ~1.5 GB RAM)
`.env.example` defaults to `COMPOSE_FILE=docker-compose.yml:docker-compose.mock-mosip.yml`.

```bash
docker compose up -d --build

# Open Web Gateway:     http://localhost:8000
# Open Mock IDRepo:     http://localhost:8081
# Open Keycloak Admin:  http://localhost:8080 (admin / admin)
# PostgreSQL Database:  localhost:5432
```

#### Option B: Real MOSIP 1.2.0.1 Stack (~6 GB RAM)
Runs real MOSIP `idrepo`, `idgenerator`, `masterdata`, `keymanager`, `biosdk-service`, SeaweedFS S3 `objectstore`, `config-files`, PostgreSQL, and Keycloak. Adding `:docker-compose.traefik.yml` at the end of `COMPOSE_FILE` enables bundled Traefik (`*.localhost` URLs on `TRAEFIK_HTTP_PORT`, default `80`); omitting it exposes direct localhost ports without binding `TRAEFIK_HTTP_PORT`. First boot runs one-shot `docker-compose.mosip-init.yml` jobs automatically (safe and idempotent on restarts):

```ini
# Set in .env:
COMPOSE_FILE=docker-compose.yml:docker-compose.mosip.yml:docker-compose.mosip-init.yml:docker-compose.traefik.yml
```

```bash
docker compose up -d --build
```

| Service | `*.localhost` URL (Traefik) | Direct Port |
|---|---|---|
| `register-id` Web Gateway | `http://register.localhost` | `http://localhost:8000` |
| Keycloak IAM | `http://iam.localhost/auth` | `http://localhost:8080/auth` |
| MOSIP IDRepo | `http://idrepo.localhost/idrepository/v1/identity/actuator/health` | `http://localhost:8081` |
| MOSIP ID Generator | `http://idgenerator.localhost/v1/idgenerator/actuator/health` | — |
| MOSIP BioSDK Server | `http://biosdk.localhost/biosdk-service/actuator/health` | — |
| MOSIP Masterdata | `http://masterdata.localhost/v1/masterdata/actuator/health` | — |
| MOSIP Keymanager | `http://keymanager.localhost/v1/keymanager/actuator/health` | — |
| SeaweedFS S3 Store | `http://s3.localhost` | — |
| MOSIP Config Files | `http://config.localhost` | — |

### 3. Windows Setup (Docker Desktop + PowerShell)

1. **Git line endings (required by `scripts/check-data-guard.sh`):**
   ```powershell
   git config core.autocrlf input
   ```
2. **Docker Desktop resources:** Allocate at least **6–8 GB RAM** in Docker Desktop settings for the real MOSIP stack (or ~1.5 GB for the default mock stack).
3. **Environment setup:**
   ```powershell
   Copy-Item .env.example .env
   ```
   `.env.example` sets `COMPOSE_PATH_SEPARATOR=:` so colon-separated `COMPOSE_FILE` values work identically in PowerShell and Git Bash.
4. **Start the stack:**
   ```powershell
   docker compose up -d --build
   ```
5. **Run live MOSIP functional tests (PowerShell):**
   ```powershell
   $env:MOSIP_STACK_URL="http://localhost:8000"
   uv run pytest tests/mosip_stack_test.py -v
   ```
6. **Browser access:** Chrome, Edge, and Firefox resolve `*.localhost` (such as `http://register.localhost`) to `127.0.0.1` and treat it as a secure context for WebRTC webcam capture. If you run bash scripts in `scripts/`, use **Git Bash** (not WSL `/mnt/...` or Windows `cmd.exe`).

### 4. Run Locally with uv (Hybrid Mode)
```bash
# 1. Start background datastores
docker compose up -d redis postgres keycloak

# 2. Run Web Server locally
uv run register-id web
```

### 5. Run Pre-Push Checks
```bash
bash scripts/check.sh
```

### 6. Run Live MOSIP Stack Functional Tests
```bash
# Direct localhost ports (mosip realm)
MOSIP_STACK_URL=http://localhost:8000 uv run pytest tests/mosip_stack_test.py -v

# Traefik *.localhost + dedicated register-id realm
MOSIP_STACK_URL=http://register.localhost \
MOSIP_IDREPO_HEALTH_URL=http://idrepo.localhost/idrepository/v1/identity/actuator/health \
MOSIP_KEYCLOAK_URL=http://iam.localhost/auth \
MOSIP_KEYCLOAK_REALM=register-id \
uv run pytest tests/mosip_stack_test.py -v
```

### 7. Two-Stage Keycloak Login (UIN, then Face or Password)
Stage 1 asks for a UIN, username or email. Stage 2 shows the camera to a user with a face and the password form to everyone else. A user with both can switch with "Try Another Way".

Build the plug-in JAR inside Docker (**no local Java or Maven required**). It exports to `dist/`, and local Keycloak copies it into `standalone/deployments/` on every container start:
```bash
bash scripts/build-keycloak-plugin.sh
docker compose restart keycloak   # required if keycloak was already running before the JAR was built
```

**Option 1 — Dedicated realm (`register-id`, keeps MOSIP's `mosip` realm untouched):**
1. Set `FACE_LOGIN_REDEEM_SECRET` and `KEYCLOAK_ADMIN_CLIENT_SECRET` in `.env` first (so `generate-keycloak-realm.py` reads the exact same secrets `app` uses).
2. Generate both the face-login (`dist/register-id-realm-face.json`) and password-only (`dist/register-id-realm.json`) realm JSONs with your chosen initial desk admin user:
   ```bash
   uv run python scripts/generate-keycloak-realm.py \
     --mode both \
     --realm register-id \
     --app-base http://register.localhost \
     --extra-redirect-uri http://localhost:8000/api/login/callback \
     --extra-redirect-uri http://localhost:8000/api/desk/login/callback \
     --admin-username deskadmin
   ```
   *(Prompts interactively for the initial admin password and writes `0600` files in `dist/`, which git ignores.)*
3. Point `.env` at the new realm while keeping MOSIP backend service tokens on `mosip`:
   ```ini
   KEYCLOAK_REALM="register-id"
   IDREPO_KEYCLOAK_REALM="mosip"
   KEYCLOAK_REALM_IMPORT_FILE="register-id-realm-face.json"  # or register-id-realm.json without the face JAR
   ```
4. Apply changes (`docker compose up -d --build` — `mosip-keycloak-init` automatically imports `KEYCLOAK_REALM_IMPORT_FILE` if the realm does not exist yet):
   ```bash
   docker compose up -d --build
   ```
   *(If you regenerate the JSON for an existing realm, delete the realm in Keycloak first and re-run `docker compose up -d mosip-keycloak-init`.)*
5. **Direct login URLs:**
   - Citizen login: `http://register.localhost/api/login/start?return=/id`
   - Desk / staff login (`officer` / `admin`): `http://register.localhost/api/desk/login/start`
   - Keycloak Account Console: `http://iam.localhost/auth/realms/register-id/account`
6. **Any other Keycloak 16.1.1 (e.g. Sandbox Kit):** Copy `dist/register-id-face-login.jar` into `standalone/deployments/`, then in the admin console choose **Add realm → Select file →** `dist/register-id-realm-face.json` **→ Create** (and keep `IDREPO_KEYCLOAK_REALM=mosip` on `register-id`).

**Option 2 — Realm `mosip` (modify the existing `mosip` realm instead):**
Set `FACE_LOGIN_REDEEM_SECRET` in `.env` and run:
```bash
mkdir -p keycloak/face-login/target && cp dist/register-id-face-login.jar keycloak/face-login/target/
uv run python scripts/keycloak_face_login.py
```

### 8. Accessing a Remote VM with a Laptop Webcam (SSH Tunnel)
Browsers only allow WebRTC webcam capture on HTTPS or `*.localhost` (`127.0.0.1`). When running the stack on a headless Linux VM (`<vm-ip>`), forward port `80` from your laptop over SSH:

- **Linux / macOS laptop:**
  ```bash
  sudo ssh -N -L 80:127.0.0.1:80 <user>@<vm-ip>
  ```
- **Windows laptop (Administrator PowerShell):**
  ```powershell
  ssh -N -L 80:127.0.0.1:80 <user>@<vm-ip>
  ```
*(If `TRAEFIK_HTTP_PORT` on the VM is not `80`, replace `:80` on the right-hand side with `:8880` or your port.)*

Then open `http://register.localhost` and `http://iam.localhost/auth` in your laptop's browser — webcam capture and `*.localhost` redirects work natively without `/etc/hosts` edits.

---

## 🛠️ Operational Scripts (`scripts/`)

| Script | Purpose | Usage |
|---|---|---|
| **[`check.sh`](scripts/check.sh)** | Pre-push verification (data guard and tests) | `bash scripts/check.sh` |
| **[`build-keycloak-plugin.sh`](scripts/build-keycloak-plugin.sh)** | Build Keycloak face-login JAR in Docker into `dist/` | `bash scripts/build-keycloak-plugin.sh` |
| **[`generate-keycloak-realm.py`](scripts/generate-keycloak-realm.py)** | Generate importable Keycloak realm JSONs (with & without face login) | `python3 scripts/generate-keycloak-realm.py` |
| **[`release.sh`](scripts/release.sh)** | Cut release tag, push to origin, build GHCR image & plugin release assets | `bash scripts/release.sh v0.1.0` |
| **[`release.sh pr`](scripts/release.sh)** | Open promotion PR to `stg` or `main` | `bash scripts/release.sh pr stg` / `pr main` |
| **[`deploy.sh`](scripts/deploy.sh)** | Deploy stack (Docker Compose or local `uv`) with smoke tests | `bash scripts/deploy.sh dev` |
| **[`smoke-test.sh`](scripts/smoke-test.sh)** | End-to-end post-deployment health & route checks | `bash scripts/smoke-test.sh http://localhost:8000` |
| **[`check-data-guard.sh`](scripts/check-data-guard.sh)** | Verify sensitive data guard and file hygiene | `bash scripts/check-data-guard.sh` |

---

## 📚 Detailed Documentation (`docs/`)

Technical details, architecture specifications, and implementation schedules are organized in [`docs/`](docs/):

### 🏛️ Architecture & Project Operations
- **[Hands-On User Manual & POC Guide](docs/user-manual.md)**: Step-by-step developer guide to spin up the stack, test WebRTC liveness, enroll citizen biometrics, verify 1:1 match, and test spoof rejection.
- **[Objectives & Weekly Milestones](docs/objectives-and-milestones.md)**: Implementation goals, system architecture, RACI matrix, and 8-week delivery milestones (Weeks 1–8).
- **[Business Requirements](docs/business-requirements.pdf)**: Accessibility, security, modularity, and standardization, plus the enroll and 1:1 walkthrough of the [current system diagram](docs/diagrams/current-system.pdf). Source: [`docs/business-requirements.tex`](docs/business-requirements.tex).
- **[Citizen Portal Technology](docs/tech-stack.pdf)**: Vite, React, TanStack Router, pnpm, and the branding kit, and which business requirement each part of the portal carries. Source: [`docs/tech-stack.tex`](docs/tech-stack.tex).
- **[Deployment manual](docs/deployment-manual.md)**: What the Sandbox Kit must provide (IDRepo, idgenerator, Keycloak, Redis, optional SMTP), the Helm values, and how to check a deploy. Docker Compose is local only.
- **[CI/CD notes](docs/deployment.md)**: Release tagging, the local Traefik overlay, and the legacy SSH/NetBird host deploy. Staging and production follow the deployment manual.
- **[AI Agent Invariants (`AGENTS.md`)](AGENTS.md)**: Operational invariants and architectural guidelines for AI coding assistants.

---

## 📁 Project Structure

```
.
├── .devcontainer/               # VS Code Dev Container configuration
├── .github/                     # GitHub Actions CI/CD workflows and composite actions
├── branding/                    # Official AIT colors, typography, and logos
├── db/                          # Local PostgreSQL initialization SQL scripts
├── docs/                        # Architecture, roadmap & deployment documentation
│   ├── objectives-and-milestones.md # Core specification & 8-week delivery plan
│   ├── deployment-manual.md     # Kit deploy: MOSIP, Keycloak, Helm values, and checks
│   └── deployment.md            # Release notes and the legacy SSH/NetBird host deploy
├── keycloak/                    # Keycloak face-login SPI source (face-login/) & base flow export (realm-base-flows.json)
├── scripts/                     # Automation, release, and deployment scripts
├── src/
│   ├── mock/                    # Local mock MOSIP services (used by docker-compose.mock-mosip.yml; stripped from production runner image)
│   ├── project/                 # FastAPI web gateway package (web/, CLI, environment)
│   └── register_id/             # Citizen Registration Gateway (Liveness, Matcher, CBEFF, IDRepo REST Client, Application & Auth Stores)
├── web/                         # React/Vite citizen portal frontend
├── .env.example                 # Single environment configuration template
├── AGENTS.md                    # Operational guidelines for AI agents
├── docker/
│   ├── app/                     # App container build (Dockerfile)
│   ├── keycloak/                # Docker build for Keycloak face-login plugin JAR (Dockerfile)
│   └── mosip/                   # Build stages, config server, and idempotent init scripts for real MOSIP 1.2.0.1
├── docker-compose.yml           # Base compose stack (App + Redis)
├── docker-compose.mock-mosip.yml # Lightweight mock MOSIP overlay (Mock IDRepo + PostgreSQL + Keycloak IAM)
├── docker-compose.mosip.yml     # Real MOSIP 1.2.0.1 overlay (IDRepo, IDGenerator, Masterdata, Keymanager, BioSDK, S3, Config, Postgres, Keycloak)
├── docker-compose.mosip-init.yml # One-shot bootstrap jobs for Real MOSIP (DB init, Keycloak init, Keymanager keys)
├── helm/register-id/            # Staging and production Helm chart (Kit owns ingress)
├── docker-compose.traefik.yml   # Optional local Traefik (*.localhost) reverse proxy overlay
├── tests/                       # Opt-in live stack functional tests (mosip_stack_test.py)
├── pyproject.toml               # Project dependencies and packaging (register-id)
└── README.md
```

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
