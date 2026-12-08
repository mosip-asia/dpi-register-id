#!/usr/bin/env python3
"""Static file server + minimal Spring Cloud Config server for local MOSIP 1.2.0.1."""

from __future__ import annotations

import json
import os
import re
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote

SRV_ROOT = Path(os.environ.get("MOSIP_CONFIG_SRV_DIR", "/srv")).resolve()
PLACEHOLDER_RE = re.compile(r"\$\{([A-Za-z0-9_.-]+)(?::([^}]*))?\}")


def _parse_properties(path: Path) -> dict[str, str]:
    props: dict[str, str] = {}
    if not path.is_file():
        return props
    pending = ""
    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.rstrip("\r")
        if not pending:
            stripped = line.lstrip()
            if not stripped or stripped.startswith("#") or stripped.startswith("!"):
                continue
        if line.endswith("\\") and not line.endswith("\\\\"):
            pending += line[:-1]
            continue
        full = (pending + line).lstrip()
        pending = ""
        if "=" in full:
            key, val = full.split("=", 1)
        elif ":" in full:
            key, val = full.split(":", 1)
        else:
            continue
        props[key.strip()] = val.strip()
    return props


def _resolve_value(val: str, merged: dict[str, str], seen: set[str]) -> str:
    def _sub(match: re.Match[str]) -> str:
        name = match.group(1)
        default = match.group(2)
        if name in seen:
            return match.group(0)
        if name in os.environ:
            return os.environ[name]
        if name in merged:
            return _resolve_value(merged[name], merged, seen | {name})
        if default is not None:
            return default
        return match.group(0)

    current = val
    for _ in range(6):
        updated = PLACEHOLDER_RE.sub(_sub, current)
        if updated == current:
            break
        current = updated
    return current


def _cloud_config_payload(app: str, profile: str, label: str) -> dict:
    merged: dict[str, str] = {}
    names = [part.strip() for part in app.split(",") if part.strip()]
    ordered_files: list[Path] = [SRV_ROOT / "application-default.properties"]
    for name in names:
        ordered_files.append(SRV_ROOT / f"{name}-default.properties")
        ordered_files.append(SRV_ROOT / f"{name}-{profile}.properties")
    ordered_files.extend(
        [
            SRV_ROOT / "local.properties",
            SRV_ROOT / "local-kernel.properties",
            SRV_ROOT / "local-keymanager.properties",
            SRV_ROOT / "local-idgenerator.properties",
        ]
    )
    for path in ordered_files:
        merged.update(_parse_properties(path))

    resolved = {k: _resolve_value(v, merged, {k}) for k, v in merged.items()}
    return {
        "name": app,
        "profiles": [profile],
        "label": label,
        "version": label,
        "state": None,
        "propertySources": [
            {"name": f"local-mosip-config:{app}:{profile}", "source": resolved}
        ],
    }


class MosipConfigHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(SRV_ROOT), **kwargs)

    def do_GET(self) -> None:
        raw_path = unquote(self.path.split("?", 1)[0])
        rel = raw_path.lstrip("/")
        if raw_path == "/health":
            body = b'{"status":"UP"}\n'
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        candidate = (SRV_ROOT / rel).resolve()
        if rel and candidate.is_file() and SRV_ROOT in candidate.parents:
            super().do_GET()
            return

        parts = [p for p in rel.split("/") if p]
        static_exts = (".json", ".xsd", ".xml", ".mvel", ".properties", ".ico", ".html")
        if len(parts) in (2, 3) and not rel.endswith(static_exts):
            app = parts[0]
            profile = parts[1]
            label = parts[2] if len(parts) == 3 else "v1.2.0.1"
            body = json.dumps(_cloud_config_payload(app, profile, label)).encode("utf-8")
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        super().do_GET()

    def log_message(self, format: str, *args) -> None:
        return


def main() -> None:
    port = int(os.environ.get("CONFIG_SERVER_PORT", "8000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), MosipConfigHandler)
    server.serve_forever()


if __name__ == "__main__":
    main()
