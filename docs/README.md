# 📖 Documentation Directory (`docs/`)

This directory contains technical architecture specifications, deployment procedures, and foundation tutorials for the **`register-id`** repository.

---

## 🏛️ Architecture & Guides

| Document | Description |
|---|---|
| **[`business-requirements.pdf`](business-requirements.pdf)** | **Business requirements:** Accessibility, security, modularity, and standardization for the gateway, with a walkthrough of enrollment and 1:1 authentication against [`diagrams/current-system.pdf`](diagrams/current-system.pdf). Source: [`business-requirements.tex`](business-requirements.tex). |
| **[`tech-stack.pdf`](tech-stack.pdf)** | **Citizen portal:** Vite, React, TanStack Router, pnpm, and the branding kit, and which business requirement each part of the portal carries. Source: [`tech-stack.tex`](tech-stack.tex). |
| **[`user-manual.md`](user-manual.md)** | **Hands-On User Manual:** Step-by-step walkthrough for developers to spin up the stack, test WebRTC liveness, enroll citizen biometrics into IDRepo, verify 1:1 match, and test spoof rejection. |
| **[`objectives-and-milestones.md`](objectives-and-milestones.md)** | **Primary Project Specification:** Zero-hardware citizen onboarding, ISO/IEC 30107-3 PAD liveness, ISO 19794-5 CBEFF packaging, MOSIP IDRepo & Keycloak IAM bridge, RACI matrix, and 8-week delivery milestones (Weeks 1–8). |
| **[`access.md`](access.md)** | **Roles and routes:** `reader`, `officer`, and `admin`, what a citizen session and activity grant can call, and every HTTP route. |
| **[`deployment-manual.md`](deployment-manual.md)** | **Deployment manual:** MOSIP, Keycloak, Redis, and optional SMTP for the Sandbox Kit, the Helm value table, and how to check a deploy. |
| **[`deployment.md`](deployment.md)** | **Release notes and legacy host deploy:** image tagging, the local Traefik overlay, and the old SSH/NetBird staging path. Follow the deployment manual for a Kit install. |
| **[`working-tree.md`](working-tree.md)** | **Feature commits on `dev`:** Hash embedder, head-sweep verification, the citizen portal, browser face matching, the `face_template` key change, the registration QR, the ID card, confirmation mail, the lock on issued ID details, clearing a shared browser, and the pytest guards that keep one person's card and activity off another number. Face login is isolated on `dev-feat/face-login` and is not on `dev`. |
| **[`../branding/README.md`](../branding/README.md)** | **Branding kit:** Official AIT color, type, and logo rules. The portal imports `tokens.css`. The specimen page is not a route. |
| **[`../AGENTS.md`](../AGENTS.md)** | **Operational Invariants:** Coding guidelines, branching model (`dev` -> `stg` -> `main`), sensitive data guard rules, and release automation. |

---

## 🎓 Template Tutorials (`docs/tutorial/`)

The starter template includes foundational guides for the hybrid Python stack:

| Tutorial | Description |
|---|---|
| **[`tutorial/fastapi-web.md`](tutorial/fastapi-web.md)** | Running FastAPI REST endpoints, Jinja2 template rendering, and `/health` checks. |
| **[`tutorial/celery-processor.md`](tutorial/celery-processor.md)** | Distributed background task queue with Celery and Redis. |
| **[`tutorial/django.md`](tutorial/django.md)** | Reusable Django modular apps, `django_manage.py` commands, and dev harness. |
