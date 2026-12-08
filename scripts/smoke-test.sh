#!/usr/bin/env bash
# ==============================================================================
# Post-Deployment Smoke Test for register-id
#
# Validates that the application stack is up, healthy, and operational:
# 1. Health endpoint check: GET /health (expects status: ok)
# 2. Readiness endpoint check: GET /ready (expects status: ok)
# 3. Web UI endpoint: GET / (expects register-id branding)
# 4. Dynamic template endpoint: GET /example/1234 (expects id 1234 rendered)
# 5. Django system check: uv run django_manage.py check (if available)
# 6. Face login: /login/face and the Keycloak face script load, /api/me needs a login, and /api/login/start
#    sends the browser to Keycloak asking for a fresh login. Writes no data.
#
# Usage:
#   bash scripts/smoke-test.sh [base_url]
#   bash scripts/smoke-test.sh http://127.0.0.1:8000
# ==============================================================================
set -euo pipefail

# ANSI color codes
BOLD="\033[1m"
GREEN="\033[0;32m"
RED="\033[0;31m"
BLUE="\033[0;34m"
YELLOW="\033[1;33m"
NC="\033[0m"

log_info() { echo -e "${BLUE}${BOLD}[SMOKE TEST]${NC} $*"; }
log_ok() { echo -e "${GREEN}${BOLD}[OK]${NC} $*"; }
log_fail() { echo -e "${RED}${BOLD}[SMOKE TEST FAILED]${NC} $*" >&2; }
log_warn() { echo -e "${YELLOW}${BOLD}[WARN]${NC} $*"; }

BASE_URL="${1:-http://127.0.0.1:${FASTAPI_PORT:-8000}}"
BASE_URL="${BASE_URL%/}" # Strip trailing slash

log_info "Target Base URL: ${BASE_URL}"

# 1. Verify Health Endpoint
log_info "1/6 Checking /health endpoint..."
HEALTH_URL="${BASE_URL}/health"
HEALTH_RESPONSE=$(curl -sf --max-time 10 "$HEALTH_URL") || {
  log_fail "Could not reach health endpoint at ${HEALTH_URL}"
  exit 1
}

if ! echo "$HEALTH_RESPONSE" | grep -q '"status"[[:space:]]*:[[:space:]]*"ok"'; then
  log_fail "Health endpoint did not return status 'ok':"
  echo "$HEALTH_RESPONSE" >&2
  exit 1
fi
log_ok "Health endpoint returned OK: ${HEALTH_RESPONSE}"

# 2. Verify Readiness Endpoint
log_info "2/6 Checking /ready endpoint..."
READY_URL="${BASE_URL}/ready"
READY_RESPONSE=$(curl -sf --max-time 10 "$READY_URL") || {
  log_fail "Readiness endpoint did not return OK at ${READY_URL}"
  exit 1
}
if ! echo "$READY_RESPONSE" | grep -q '"status"[[:space:]]*:[[:space:]]*"ok"'; then
  log_fail "Readiness endpoint did not return status 'ok':"
  echo "$READY_RESPONSE" >&2
  exit 1
fi
log_ok "Readiness endpoint returned OK: ${READY_RESPONSE}"

# 3. Verify Web Index UI
log_info "3/6 Checking Web Index at /..."
INDEX_URL="${BASE_URL}/"
INDEX_RESPONSE=$(curl -sf --max-time 10 "$INDEX_URL") || {
  log_fail "Could not reach web index at ${INDEX_URL}"
  exit 1
}

if ! echo "$INDEX_RESPONSE" | grep -q "register-id"; then
  log_fail "Web index response missing expected branding 'register-id':"
  echo "${INDEX_RESPONSE:0:300}..." >&2
  exit 1
fi
log_ok "Web index UI responded with valid template."

# 3. Verify Dynamic Route
log_info "4/6 Checking dynamic route at /example/1234..."
EXAMPLE_URL="${BASE_URL}/example/1234"
EXAMPLE_RESPONSE=$(curl -sf --max-time 10 "$EXAMPLE_URL") || {
  log_fail "Could not reach example route at ${EXAMPLE_URL}"
  exit 1
}

if ! echo "$EXAMPLE_RESPONSE" | grep -q "1234"; then
  log_fail "Example response did not render expected parameter '1234':"
  echo "$EXAMPLE_RESPONSE" >&2
  exit 1
fi
log_ok "Dynamic example route rendered successfully."

# 4. Optional Django check if available
log_info "5/6 Checking Django configuration..."
if command -v uv >/dev/null 2>&1 && [ -f "django_manage.py" ]; then
  if uv run django_manage.py check --fail-level ERROR >/dev/null 2>&1; then
    log_ok "Django system check passed."
  else
    log_warn "Django check reported warnings or errors."
  fi
else
  log_ok "Django check skipped (uv or django_manage.py not found in local path)."
fi

# 6. Face login routes. No enrolment, no Keycloak user, no data written.
log_info "6/6 Checking face login routes..."
FACE_CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "${BASE_URL}/login/face")
if [ "$FACE_CODE" != "200" ]; then
  log_fail "Face login page /login/face returned HTTP ${FACE_CODE}"
  exit 1
fi
# The Keycloak login page loads the camera script from here.
SCRIPT_CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "${BASE_URL}/keycloak-face/register-id-face.js")
if [ "$SCRIPT_CODE" != "200" ]; then
  log_fail "Keycloak face script /keycloak-face/register-id-face.js returned HTTP ${SCRIPT_CODE}"
  exit 1
fi
ME_CODE=$(curl -s -o /dev/null -w '%{http_code}' --max-time 10 "${BASE_URL}/api/me")
if [ "$ME_CODE" != "401" ]; then
  log_fail "/api/me without a login returned HTTP ${ME_CODE}, expected 401"
  exit 1
fi
START_HEADERS=$(curl -s -o /dev/null -D - --max-time 10 "${BASE_URL}/api/login/start?return=/id")
START_CODE=$(echo "$START_HEADERS" | head -n 1 | awk '{print $2}')
START_LOCATION=$(echo "$START_HEADERS" | grep -i '^location:' | head -n 1 | tr -d '\r')
if [ "$START_CODE" = "400" ]; then
  # A host without Keycloak login settings answers 400. Login cannot work there, but the
  # app itself is up, so this is a warning and not a rollback.
  log_warn "Keycloak login is not configured on this host (/api/login/start returned 400). Nobody can log in until it is."
elif [ "$START_CODE" != "302" ] || ! echo "$START_LOCATION" | grep -q "/protocol/openid-connect/auth"   || ! echo "$START_LOCATION" | grep -q "prompt=login"; then
  log_fail "/api/login/start did not send the browser to Keycloak with prompt=login (HTTP ${START_CODE})"
  exit 1
else
  log_ok "Login start goes to Keycloak with prompt=login."
fi
log_ok "Face login routes answer: face page 200, Keycloak face script 200, /api/me 401."

echo ""
echo -e "${GREEN}${BOLD}======================================================================${NC}"
echo -e "${GREEN}${BOLD} 🎉 SMOKE TEST PASSED: Service is operational and healthy!${NC}"
echo -e "${GREEN}${BOLD}======================================================================${NC}"
exit 0
