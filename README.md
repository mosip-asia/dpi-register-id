<div align="center">

# 🪪 register-id

**DPI Citizen Registration Gateway & Zero-Hardware Onboarding Portal**  
*Part of the MOSIP Asia Digital Public Infrastructure (DPI) Suite — Agency A: National Identity Authority (`register.<domain>`)*

[![CI & Docker Build](https://github.com/mosip-asia/dpi-register-id/actions/workflows/ci.yml/badge.svg)](https://github.com/mosip-asia/dpi-register-id/actions/workflows/ci.yml)
[![Deployment](https://github.com/mosip-asia/dpi-register-id/actions/workflows/cd.yml/badge.svg)](https://github.com/mosip-asia/dpi-register-id/actions/workflows/cd.yml)
[![Python Version](https://img.shields.io/badge/python-3.13%2B-3776AB.svg?style=flat&logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136%2B-009688.svg?style=flat&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![Django](https://img.shields.io/badge/Django-6.0-092E20.svg?style=flat&logo=django&logoColor=white)](https://www.djangoproject.com/)
[![Celery](https://img.shields.io/badge/Celery-5.6-37814A.svg?style=flat&logo=celery&logoColor=white)](https://docs.celeryq.dev/)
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
    Viewfinder -->|"2. Validated JPEG Frame"| Gateway["register-id Backend<br/>(FastAPI / Django)"]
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
2. **Release & GHCR**: Releases are cut from `dev` using `bash scripts/release.sh vX.Y.Z`. Pushing the tag triggers CI tests and builds/pushes Docker images to GitHub Container Registry (`ghcr.io/mosip-asia/dpi-register-id`).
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
Runs real MOSIP `idrepo`, `idgenerator`, `masterdata`, `keymanager`, `biosdk-service`, SeaweedFS S3 `objectstore`, `config-files`, PostgreSQL, and Keycloak. First boot runs one-shot `docker-compose.mosip-init.yml` jobs automatically (safe and idempotent on restarts):

```ini
# Set in .env:
COMPOSE_FILE=docker-compose.yml:docker-compose.mosip.yml:docker-compose.mosip-init.yml
```

```bash
docker compose up -d --build
```

#### Option C: Real MOSIP + Local Traefik (`*.localhost` URLs)
Add `docker-compose.mosip-traefik.yml` to route every service under `*.localhost` on `TRAEFIK_HTTP_PORT` (default `80`) with zero external network setup:

```ini
# Set in .env:
COMPOSE_FILE=docker-compose.yml:docker-compose.mosip.yml:docker-compose.mosip-init.yml:docker-compose.mosip-traefik.yml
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

# 3. (Optional) Run Background Celery Worker
uv run register-id celery worker
```

### 5. Run Pre-Push Checks
```bash
bash scripts/check.sh
```

### 6. Run Live MOSIP Stack Functional Tests
```bash
MOSIP_STACK_URL=http://localhost:8000 uv run pytest tests/mosip_stack_test.py -v
```

---

## 🛠️ Operational Scripts (`scripts/`)

| Script | Purpose | Usage |
|---|---|---|
| **[`check.sh`](scripts/check.sh)** | Pre-push verification (data guard, tests, Django check) | `bash scripts/check.sh` |
| **[`release.sh`](scripts/release.sh)** | Cut release tag, push to origin, build GHCR image | `bash scripts/release.sh v0.1.0` |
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

### 🎓 Starter Foundation Tutorials (`docs/tutorial/`)
- **[FastAPI & Web Service](docs/tutorial/fastapi-web.md)**: REST endpoints, Jinja2 templates, `/health` check, and routing.
- **[Celery & Background Tasks](docs/tutorial/celery-processor.md)**: Asynchronous task queuing, Redis configuration, and process supervision.
- **[Django Modular Apps](docs/tutorial/django.md)**: Reusable app architecture, `django_manage.py`, migrations, and settings.

---

## 📁 Project Structure

```
.
├── .devcontainer/               # VS Code Dev Container configuration
├── .github/                     # GitHub Actions CI/CD workflows and composite actions
├── data/                        # Local data directory (ignored by git)
├── docs/                        # Architecture, roadmap & deployment documentation
│   ├── objectives-and-milestones.md # Core specification & 8-week delivery plan
│   ├── deployment-manual.md     # Kit deploy: MOSIP, Keycloak, Helm values, and checks
│   ├── deployment.md            # Release notes and the legacy SSH/NetBird host deploy
│   └── tutorial/                # Foundation tutorials (FastAPI, Celery, Django)
├── logs/                        # Application logs (ignored by git)
├── models/                      # Model checkpoints and weights (ignored by git)
├── notebooks/                   # Jupyter notebooks (0-starter.ipynb)
├── scripts/                     # Automation, release, and deployment scripts
├── src/
│   ├── register_id/             # Citizen Registration Gateway (Liveness, Matcher, CBEFF, IDRepo REST Client, Mock IDRepo Service)
│   ├── project/                 # Core application package
│   │   ├── web/                 # FastAPI routes, templates, WebRTC viewfinder
│   │   ├── processor/           # Processor module (demo/tutorial)
│   │   └── processor_celery/    # Async background task processors (demo/tutorial)
│   ├── django_core/             # Django dev harness and routing
│   └── django_module/           # Reusable Django module example
├── .env.example                 # Single environment configuration template
├── AGENTS.md                    # Operational guidelines for AI agents
├── django_manage.py             # Django entrypoint script
├── docker/
│   └── mosip/                   # Build stages, config server, and idempotent init scripts for real MOSIP 1.2.0.1
├── docker-compose.yml           # Base compose stack (App + Redis)
├── docker-compose.mock-mosip.yml # Lightweight mock MOSIP overlay (Mock IDRepo + PostgreSQL + Keycloak IAM)
├── docker-compose.mosip.yml     # Real MOSIP 1.2.0.1 overlay (IDRepo, IDGenerator, Masterdata, Keymanager, BioSDK, S3, Config, Postgres, Keycloak)
├── docker-compose.mosip-init.yml # One-shot bootstrap jobs for Real MOSIP (DB init, Keycloak init, Keymanager keys)
├── docker-compose.mosip-traefik.yml # Local Traefik (*.localhost) overlay for Real MOSIP
├── helm/register-id/            # Staging and production Helm chart (Kit owns ingress)
├── docker-compose.traefik.yml   # Optional HTTPS Traefik overlay
├── tests/                       # Opt-in live stack functional tests (mosip_stack_test.py)
├── Dockerfile                   # Multi-stage production container build
├── pyproject.toml               # Project dependencies and packaging (register-id)
└── README.md
```

---

## 📄 License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
