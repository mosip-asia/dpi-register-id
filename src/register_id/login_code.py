"""
One-time codes that let Keycloak finish a citizen login after a face match.

A code lasts about 60 seconds. Only the sha256 hex digest is stored, with the
UIN and the Keycloak attempt it belongs to. The plaintext is returned once
from ``issue_code`` and is never written here again. This is not the activity
grant and it is not a Keycloak password.

Storage follows the process environment unless a caller injects a store or a directory:
- REDIS_URL set: one JSON object at the Redis key ``register-id:login-codes``.
  A down Redis raises. There is no silent file fallback, including when
  ``FILE_STORE=1`` is also set.
- REDIS_URL unset: raise. ``FILE_STORE=1`` is an explicit opt-in that writes
  JSON under LOG_DIR, or under a directory in the system temp dir when LOG_DIR
  is unset.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import secrets
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

REDIS_LOGIN_CODES_KEY = "register-id:login-codes"
LOGIN_CODE_TTL_SECONDS = 60
FACE_LOGIN_HEADER = "X-Register-Id-Face-Login"
LOGIN_CODE_REJECTED = "login code was not accepted"
_CODES_FILENAME = "login-codes.json"
_ATTEMPT = re.compile(r"^[A-Za-z0-9_-]{32,128}$")
_REDEEM_LIMIT = 30
_FACE_CHECK_LIMIT = 300
_REDEEM_WINDOW_SECONDS = 60
_file_lock = threading.Lock()
_directory_lock = threading.Lock()
_redeem_lock = threading.Lock()
_redeem_hits: dict[str, list[float]] = {}


class LoginCodeStore(Protocol):
    """One JSON object of code digest to row."""

    def load(self) -> dict[str, Any]: ...

    def save(self, rows: dict[str, Any]) -> None: ...


def issue_code(
    uin: str,
    attempt: str,
    *,
    store: LoginCodeStore | None = None,
    path: str | os.PathLike[str] | None = None,
    now: float | None = None,
) -> str:
    """Return a new plaintext code for this UIN and Keycloak attempt. Only its hash is stored."""
    subject = _require_uin(uin)
    bound = _require_attempt(attempt)
    issued_at = time.time() if now is None else now
    token = secrets.token_urlsafe(32)
    digest = _hash_token(token)

    def mutate(rows: dict[str, Any]) -> str:
        live = _without_expired(rows, issued_at)
        rows.clear()
        rows.update(live)
        rows[digest] = {
            "uin": subject,
            "attempt": bound,
            "expiresAt": issued_at + LOGIN_CODE_TTL_SECONDS,
        }
        return token

    return _update(store, path, mutate)


def redeem_code(
    code: str,
    uin: str,
    attempt: str,
    *,
    store: LoginCodeStore | None = None,
    path: str | os.PathLike[str] | None = None,
    now: float | None = None,
) -> bool:
    """Consume a live code for this UIN and attempt. A second redeem fails."""
    if not isinstance(code, str) or not code:
        return False
    if not isinstance(uin, str) or not isinstance(attempt, str):
        return False
    digest = _hash_token(code)
    clock = time.time() if now is None else now

    def mutate(rows: dict[str, Any]) -> bool:
        live = _without_expired(rows, clock)
        rows.clear()
        rows.update(live)
        row = live.get(digest)
        if not isinstance(row, dict):
            hmac.compare_digest(digest, digest)
            return False
        attempt_ok = hmac.compare_digest(str(row.get("attempt", "")), attempt)
        uin_ok = hmac.compare_digest(str(row.get("uin", "")), uin.strip())
        if not attempt_ok or not uin_ok:
            return False
        del rows[digest]
        return True

    return _update(store, path, mutate)


def secret_ok(presented: str | None) -> bool:
    """True when the header matches FACE_LOGIN_REDEEM_SECRET. An empty secret never matches."""
    expected = os.environ.get("FACE_LOGIN_REDEEM_SECRET", "").strip()
    given = presented if isinstance(presented, str) else ""
    if not expected:
        hmac.compare_digest(given, given)
        return False
    return hmac.compare_digest(expected, given)


def allow_redeem(key: str, *, now: float | None = None) -> bool:
    """At most 30 redeems per minute for one client address."""
    return _allow("redeem", key, _REDEEM_LIMIT, now)


def allow_face_check(key: str, *, now: float | None = None) -> bool:
    """At most 300 Keycloak face checks per minute for one client address.

    Every check for every person comes from the one Keycloak pod, retries included,
    so this limit is per Keycloak and not per person. Lock-outs per UIN still apply.
    """
    return _allow("face-check", key, _FACE_CHECK_LIMIT, now)


def _allow(bucket: str, key: str, limit: int, now: float | None) -> bool:
    clock = time.time() if now is None else now
    identity = f"{bucket}:{key if isinstance(key, str) and key else 'unknown'}"
    with _redeem_lock:
        recent = [stamp for stamp in _redeem_hits.get(identity, []) if clock - stamp < _REDEEM_WINDOW_SECONDS]
        if len(recent) >= limit:
            _redeem_hits[identity] = recent
            return False
        recent.append(clock)
        _redeem_hits[identity] = recent
        return True


def reset_redeem_window() -> None:
    """Drop the in-process redeem counters. Used by tests."""
    with _redeem_lock:
        _redeem_hits.clear()


def face_return_allowed(url: str) -> bool:
    """True when the URL is this realm's Keycloak authenticator action on KEYCLOAK_PUBLIC_URL."""
    if not isinstance(url, str) or not url.strip():
        return False
    public = os.environ.get("KEYCLOAK_PUBLIC_URL", "").strip()
    realm = os.environ.get("KEYCLOAK_REALM", "mosip").strip()
    if not public or not realm or "/" in realm or ".." in realm:
        return False
    try:
        target = urlsplit(url.strip())
        base = urlsplit(public)
    except ValueError:
        return False
    if target.scheme not in {"http", "https"} or target.scheme != base.scheme:
        return False
    if target.username or target.password or target.fragment:
        return False
    if (target.hostname or "").casefold() != (base.hostname or "").casefold():
        return False
    if _port(target) != _port(base):
        return False
    base_path = base.path.rstrip("/")
    prefix = f"{base_path}/realms/{realm}/login-actions/"
    path = target.path or ""
    return path.startswith(prefix)


class FileLoginCodeStore:
    """One JSON object at ``directory / login-codes.json``."""

    def __init__(self, directory: str | os.PathLike[str]) -> None:
        self.directory = Path(directory)
        self.file_path = self.directory / _CODES_FILENAME

    def load(self) -> dict[str, Any]:
        with _file_lock:
            if not self.file_path.is_file():
                return {}
            text = self.file_path.read_text(encoding="utf-8")
        return _parse_rows(text)

    def save(self, rows: dict[str, Any]) -> None:
        payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        with _file_lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            temporary = self.file_path.with_suffix(".json.tmp")
            with temporary.open("w", encoding="utf-8") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.file_path)


class RedisLoginCodeStore:
    """The code map as one JSON string at ``register-id:login-codes``."""

    def __init__(self, url: str) -> None:
        if not url or not str(url).strip():
            raise ValueError("Redis login code URL is empty")
        self.url = str(url).strip()

    def load(self) -> dict[str, Any]:
        client = self._connect()
        try:
            raw = client.get(REDIS_LOGIN_CODES_KEY)
        finally:
            client.close()
        if raw is None:
            return {}
        return _parse_rows(_decode_redis_value(raw))

    def save(self, rows: dict[str, Any]) -> None:
        payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        client = self._connect()
        try:
            client.set(REDIS_LOGIN_CODES_KEY, payload)
        finally:
            client.close()

    def _connect(self) -> Any:
        import redis

        return redis.Redis.from_url(
            self.url,
            decode_responses=True,
            socket_connect_timeout=2.0,
            socket_timeout=2.0,
        )


def _open_store(
    store: LoginCodeStore | None,
    path: str | os.PathLike[str] | None,
) -> LoginCodeStore:
    if store is not None and path is not None:
        raise ValueError("pass store or path, not both")
    if store is not None:
        return store
    if path is not None:
        return FileLoginCodeStore(path)
    redis_url = os.environ.get("REDIS_URL", "").strip()
    if redis_url:
        _require_redis_url(redis_url)
        return RedisLoginCodeStore(redis_url)
    if os.environ.get("FILE_STORE", "").strip() == "1":
        return _file_store_from_env()
    raise RuntimeError("REDIS_URL is required for login codes")


def _file_store_from_env() -> FileLoginCodeStore:
    log_dir = os.environ.get("LOG_DIR", "").strip()
    if log_dir:
        return FileLoginCodeStore(log_dir)
    return FileLoginCodeStore(Path(tempfile.gettempdir()) / "register-id")


def _require_redis_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme not in {"redis", "rediss"}:
        raise ValueError("REDIS_URL must use the redis or rediss scheme")
    if parts.hostname is None:
        raise ValueError("REDIS_URL is missing a host")


def _update(
    store: LoginCodeStore | None,
    path: str | os.PathLike[str] | None,
    mutate: Callable[[dict[str, Any]], Any],
) -> Any:
    backend = _open_store(store, path)
    with _directory_lock:
        rows = _normalize(backend.load())
        result = mutate(rows)
        backend.save(rows)
        return result


def _normalize(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("corrupt login codes")
    return dict(raw)


def _parse_rows(text: str) -> dict[str, Any]:
    if not text.strip():
        return {}
    try:
        payload = json.loads(text)
    except json.JSONDecodeError:
        raise ValueError("corrupt login codes") from None
    if not isinstance(payload, dict):
        raise ValueError("corrupt login codes")
    return payload


def _without_expired(rows: dict[str, Any], now: float) -> dict[str, Any]:
    live: dict[str, Any] = {}
    for digest, row in rows.items():
        if not isinstance(digest, str) or len(digest) != 64:
            continue
        if not isinstance(row, dict):
            continue
        uin = row.get("uin")
        attempt = row.get("attempt")
        expires_at = row.get("expiresAt")
        if not isinstance(uin, str) or not uin:
            continue
        if not isinstance(attempt, str) or _ATTEMPT.fullmatch(attempt) is None:
            continue
        if isinstance(expires_at, bool) or not isinstance(expires_at, (int, float)):
            continue
        expires = float(expires_at)
        if expires != expires or expires in (float("inf"), float("-inf")):
            continue
        if expires <= now:
            continue
        live[digest] = {"uin": uin, "attempt": attempt, "expiresAt": expires}
    return live


def _require_uin(value: Any) -> str:
    if not isinstance(value, str):
        raise ValueError("uin must be a string")
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("uin must be non-empty")
    return cleaned


def _require_attempt(value: Any) -> str:
    if not isinstance(value, str) or _ATTEMPT.fullmatch(value) is None:
        raise ValueError("attempt must be a login attempt id")
    return value


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _decode_redis_value(item: Any) -> str:
    if isinstance(item, bytes):
        return item.decode("utf-8")
    if isinstance(item, str):
        return item
    raise ValueError("corrupt login codes")


def _port(parts: Any) -> int:
    if parts.port is not None:
        return int(parts.port)
    return 443 if parts.scheme == "https" else 80
