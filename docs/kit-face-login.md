# Face login on the Sandbox Kit

This page moved. Follow [Set up register-id face login on the Sandbox Kit](kit-keycloak-setup.md).

The login now has two steps, both on Keycloak's login page: the ID number (UIN), then the face check with the camera. The old flow on this page (a copy of the browser flow with a password form) is no longer used.

Locally, `uv run python scripts/keycloak_face_login.py` installs the plug-in and sets up the same flow for you.
