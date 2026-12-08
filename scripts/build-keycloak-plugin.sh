#!/usr/bin/env bash
# ==============================================================================
# Build the Keycloak face-login SPI plugin (Java 11 / Keycloak 16.1.1) inside
# Docker (no host Java/Maven required) and export the JAR + SHA-256 to dist/.
#
# Usage:
#   bash scripts/build-keycloak-plugin.sh [version]
#   bash scripts/build-keycloak-plugin.sh 0.1.0
# ==============================================================================
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd -P)"
cd "$ROOT_DIR"

if [[ -n "${1:-}" ]]; then
  VERSION="${1#v}"
elif TAG="$(git describe --tags --exact-match 2>/dev/null || true)" && [[ -n "$TAG" ]]; then
  VERSION="${TAG#v}"
elif SHA="$(git rev-parse --short HEAD 2>/dev/null || true)" && [[ -n "$SHA" ]]; then
  VERSION="dev-${SHA}"
else
  VERSION="0.0.0-dev"
fi

mkdir -p dist
rm -f dist/register-id-face-login.jar dist/register-id-face-login.jar.sha256

docker build \
  -f docker/keycloak/Dockerfile \
  --target artifact \
  --build-arg "BUILD_VERSION=${VERSION}" \
  --output type=local,dest=dist \
  .

if command -v sha256sum >/dev/null 2>&1; then
  (cd dist && sha256sum register-id-face-login.jar > register-id-face-login.jar.sha256)
elif command -v shasum >/dev/null 2>&1; then
  (cd dist && shasum -a 256 register-id-face-login.jar > register-id-face-login.jar.sha256)
else
  echo "Neither sha256sum nor shasum found to write checksum." >&2
  exit 1
fi

echo "Built dist/register-id-face-login.jar (version: ${VERSION})"
cat dist/register-id-face-login.jar.sha256
