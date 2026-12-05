#!/bin/sh
# Build the local face-login provider and bind it on local Keycloak.
set -eu
cd "$(dirname "$0")/.."
mvn -q -f keycloak/face-login/pom.xml test package
python3 scripts/keycloak_face_login.py
