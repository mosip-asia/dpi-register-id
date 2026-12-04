"""Single-use enrolment tickets.

The browser asks for a ticket and sends it once on enrol. The citizen then
logs in with ID number + face, so no password ticket is issued. Nothing here is rendered into HTML. A failed write keeps the UIN and the
registration id on the same ticket so a retry does not mint another one.

The record stays in a process-local dict when REDIS_URL is unset, which is
enough for one process and for tests. When REDIS_URL is set, the same record
is stored in Redis so another worker, or this process after a restart, reuses
that registration id and UIN:

- ``register-id:enroll-ticket:ticket:{token}`` — token, expiry, UIN,
  registration id, and consumed flag. The key TTL is the remaining ticket life.

A configured Redis that cannot be reached raises EnrollTicketUnavailable.
The in-memory dict is not a fallback.
"""

from __future__ import annotations

import json
import logging
import math
import os
import secrets
import threading
import time
from dataclasses import asdict, dataclass
from typing import Any

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_TICKETS: dict[str, "Attempt"] = {}
_PREFIX = "register-id:enroll-ticket:"
_UNAVAILABLE = (
    "Enrollment ticket store is unavailable. "
    "REDIS_URL is configured, so the ticket was not kept in process memory."
)


class EnrollTicketUnavailable(Exception):
    """REDIS_URL is set, but the enrolment ticket cannot be stored or read."""


def _bounded(name: str, default: int, low: int, high: int) -> int:
    raw = os.getenv(name, "").strip()
    try:
        value = int(raw) if raw else default
    except ValueError:
        value = default
    return min(max(value, low), high)


def ticket_ttl() -> int:
    return _bounded("ENROLL_TICKET_TTL_SECONDS", 900, 60, 3600)


@dataclass
class Attempt:
    ticket: str
    expires_at: float
    uin: str | None = None
    registration_id: str | None = None
    consumed: bool = False

    def alive(self, now: float) -> bool:
        return now <= self.expires_at


def reset_tickets() -> None:
    """Drop process-local tickets. Redis records are left to expire on their TTL."""
    with _LOCK:
        _TICKETS.clear()


def issue_ticket(now: float | None = None) -> Attempt:
    clock = time.time() if now is None else now
    attempt = Attempt(
        ticket=secrets.token_urlsafe(32),
        expires_at=clock + ticket_ttl(),
    )
    _save(attempt, clock)
    return attempt


def get_ticket(ticket: str, now: float | None = None) -> Attempt | None:
    if not ticket:
        return None
    clock = time.time() if now is None else now
    client = _redis_client()
    if client is None:
        with _LOCK:
            attempt = _TICKETS.get(ticket)
        if attempt is None or not attempt.alive(clock):
            return None
        return attempt
    try:
        raw = _call(lambda: client.get(_ticket_key(ticket)))
    finally:
        _close_client(client)
    if not raw:
        return None
    attempt = _load(raw)
    if not attempt.alive(clock):
        return None
    return attempt


def remember_allocation(
    attempt: Attempt,
    uin: str,
    registration_id: str,
    now: float | None = None,
) -> None:
    clock = time.time() if now is None else now
    updated = Attempt(**asdict(attempt))
    updated.uin = uin
    updated.registration_id = registration_id
    _save(updated, clock)
    attempt.uin = uin
    attempt.registration_id = registration_id


def mark_consumed(attempt: Attempt, now: float | None = None) -> None:
    """The enrolment is stored. The ticket cannot start another one."""
    clock = time.time() if now is None else now
    updated = Attempt(**asdict(attempt))
    updated.consumed = True
    _save(updated, clock)
    attempt.consumed = True


def _save(attempt: Attempt, now: float) -> None:
    client = _redis_client()
    if client is None:
        with _LOCK:
            _TICKETS[attempt.ticket] = Attempt(**asdict(attempt))
        return
    try:
        _write_redis(client, attempt, now)
    finally:
        _close_client(client)


def _write_redis(client: Any, attempt: Attempt, now: float) -> None:
    payload = _dump(attempt)
    _call(
        lambda: client.setex(
            _ticket_key(attempt.ticket),
            _positive_ttl(attempt.expires_at, now),
            payload,
        )
    )


def _positive_ttl(deadline: float, now: float) -> int:
    return max(1, math.ceil(deadline - now))


def _ticket_key(ticket: str) -> str:
    return f"{_PREFIX}ticket:{ticket}"


def _dump(attempt: Attempt) -> str:
    return json.dumps(asdict(attempt), separators=(",", ":"))


def _load(raw: str | bytes) -> Attempt:
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8")
    try:
        data = json.loads(raw)
        if not isinstance(data, dict):
            raise TypeError("ticket record is not an object")
        ticket = data["ticket"]
        uin = data.get("uin")
        registration_id = data.get("registration_id")
        consumed = data.get("consumed", False)
        if not isinstance(ticket, str):
            raise TypeError("ticket token is not a string")
        if uin is not None and not isinstance(uin, str):
            raise TypeError("uin is not a string")
        if registration_id is not None and not isinstance(registration_id, str):
            raise TypeError("registration id is not a string")
        if not isinstance(consumed, bool):
            raise TypeError("ticket flags are not booleans")
        return Attempt(
            ticket=ticket,
            expires_at=float(data["expires_at"]),
            uin=uin,
            registration_id=registration_id,
            consumed=consumed,
        )
    except (TypeError, ValueError, KeyError, json.JSONDecodeError) as exc:
        raise EnrollTicketUnavailable(_UNAVAILABLE) from exc


def _redis_url() -> str | None:
    raw = os.getenv("REDIS_URL")
    if raw is None:
        return None
    raw = raw.strip()
    return raw or None


def _redis_client() -> Any | None:
    url = _redis_url()
    if url is None:
        return None
    try:
        import redis
    except ImportError as exc:
        raise EnrollTicketUnavailable(_UNAVAILABLE) from exc
    try:
        return redis.Redis.from_url(
            url,
            socket_connect_timeout=0.5,
            socket_timeout=0.5,
            decode_responses=True,
            retry_on_timeout=False,
        )
    except Exception as exc:
        if _is_store_outage(exc):
            raise EnrollTicketUnavailable(_UNAVAILABLE) from exc
        raise


def _close_client(client: Any | None) -> None:
    if client is None:
        return
    close = getattr(client, "close", None)
    if close is None:
        return
    try:
        close()
    except Exception:
        logger.debug("Enrolment ticket Redis client close failed")


def _call(operation: Any) -> Any:
    try:
        return operation()
    except EnrollTicketUnavailable:
        raise
    except Exception as exc:
        if _is_store_outage(exc):
            raise EnrollTicketUnavailable(_UNAVAILABLE) from exc
        raise


def _is_store_outage(exc: BaseException) -> bool:
    try:
        from redis.exceptions import RedisError
    except ImportError:
        return isinstance(exc, OSError)
    return isinstance(exc, (RedisError, OSError))
