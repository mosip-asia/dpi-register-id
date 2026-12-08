"""Citizen and staff Keycloak login routes. Responses carry a session id, not a Keycloak access token."""

import logging

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, RedirectResponse

from register_id.idrepo_client import get_idrepo_client
from register_id.keycloak import get_keycloak_client
from register_id.activity_grant import issue_grant
from register_id.login_code import (
    FACE_LOGIN_HEADER,
    LOGIN_CODE_REJECTED,
    allow_redeem,
    face_return_allowed,
    redeem_code,
    secret_ok,
)
from register_id.oidc import (
    DESK_RETURN_COOKIE_NAME,
    DESK_RETURN_MAX_AGE,
    DESK_SESSION_COOKIE_NAME,
    SESSION_COOKIE_NAME,
    DeskCallbackError,
    OidcConfigError,
    OidcError,
    OidcExchangeError,
    OidcRequestError,
    OidcStoreError,
    begin_authorization,
    begin_desk_authorization,
    cookie_secure,
    end_desk_session,
    establish_desk_session,
    establish_session,
    load_desk_session,
    load_session,
    staff_return_path,
    destroy_session,
)

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api", tags=["oidc"])


def _http_error(exc: OidcError) -> HTTPException:
    if isinstance(exc, OidcStoreError):
        status_code = 503
    elif isinstance(exc, OidcExchangeError):
        status_code = 502
    elif isinstance(exc, (OidcConfigError, OidcRequestError)):
        status_code = 400
    else:
        status_code = 500
    return HTTPException(status_code=status_code, detail=str(exc))


def _set_session_cookie(response: JSONResponse | RedirectResponse, session_id: str, max_age: int) -> None:
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=session_id,
        max_age=max_age,
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
        path="/",
    )


def _clear_session_cookie(response: JSONResponse) -> None:
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
    )


def _set_desk_cookie(response: RedirectResponse | JSONResponse, session_id: str, max_age: int) -> None:
    response.set_cookie(
        key=DESK_SESSION_COOKIE_NAME,
        value=session_id,
        max_age=max_age,
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
        path="/",
    )


def _clear_desk_cookie(response: JSONResponse) -> None:
    response.delete_cookie(
        key=DESK_SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
    )


def _set_return_cookie(response: JSONResponse, return_to: str) -> None:
    response.set_cookie(
        key=DESK_RETURN_COOKIE_NAME,
        value=return_to,
        max_age=DESK_RETURN_MAX_AGE,
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
        path="/",
    )


def _clear_return_cookie(response: RedirectResponse) -> None:
    response.delete_cookie(
        key=DESK_RETURN_COOKIE_NAME,
        path="/",
        httponly=True,
        secure=cookie_secure(),
        samesite="lax",
    )


@router.get("/login/start")
def login_start(return_to: str = Query("/login", alias="return")):
    """Redirect the browser to Keycloak. After login it lands on /login or /id."""
    try:
        authorization_url = begin_authorization(return_to)
    except OidcError as exc:
        raise _http_error(exc) from exc
    return RedirectResponse(authorization_url, status_code=302)


@router.get("/desk/login/start")
def desk_login_start(return_to: str = "/staff"):
    """Redirect staff to Keycloak. They sign in with ID number + face, as citizens do."""
    try:
        authorization_url = begin_desk_authorization(return_to)
    except OidcError as exc:
        raise _http_error(exc) from exc
    return RedirectResponse(authorization_url, status_code=302)


def _desk_redirect(target: str) -> RedirectResponse:
    response = RedirectResponse(target, status_code=302)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/desk/login/callback")
def desk_login_callback(request: Request, code: str = "", state: str = "", error: str = ""):
    """Exchange the staff code, set the desk cookie, and return to the staff gate or a staff page."""
    if not code:
        target = staff_return_path(request.cookies.get(DESK_RETURN_COOKIE_NAME))
        response = _desk_redirect("/staff?notice=failed" if error else target)
        _clear_return_cookie(response)
        return response
    try:
        result = establish_desk_session(code, state)
    except DeskCallbackError as exc:
        if exc.notice == "expired":
            try:
                view = load_desk_session(request.cookies.get(DESK_SESSION_COOKIE_NAME))
            except OidcError:
                view = None
            if view is not None:
                return _desk_redirect(view["return_to"])
        return _desk_redirect(f"{exc.return_to}?notice={exc.notice}")
    except OidcError as exc:
        raise _http_error(exc) from exc
    response = _desk_redirect(result.return_to)
    _set_desk_cookie(response, result.session_id, result.max_age)
    return response


@router.post("/desk/logout")
def desk_logout(request: Request, return_to: str = "/staff"):
    """Delete the desk session, clear the cookie, and point the browser at Keycloak logout."""
    try:
        end_session, back = end_desk_session(request.cookies.get(DESK_SESSION_COOKIE_NAME), return_to)
    except OidcError as exc:
        raise _http_error(exc) from exc
    body: dict[str, str] = {"status": "logged_out"}
    if end_session:
        body["endSession"] = end_session
    response = JSONResponse(body)
    response.headers["Cache-Control"] = "no-store"
    _clear_desk_cookie(response)
    _set_return_cookie(response, back)
    return response


def _browser(request: Request) -> bool:
    return "text/html" in request.headers.get("accept", "").lower()


@router.get("/login/face/target")
def login_face_target(return_to: str = Query("", alias="return")):
    """Allow the face page to post a code only back to this realm's login action."""
    if not face_return_allowed(return_to):
        raise HTTPException(status_code=400, detail="The login return is not this Keycloak.")
    response = JSONResponse({"ok": True})
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/login/code/redeem")
async def redeem_login_code(request: Request):
    """
    Server-to-server check of a face-login code.

    The attempt must be the one stored with the code. A wrong secret, a replay,
    an expired code, and an unknown or disabled user all get the same 401 body. The code is
    not written to the response or the log.
    """
    client_host = request.client.host if request.client else "unknown"
    if not allow_redeem(client_host):
        response = JSONResponse({"detail": LOGIN_CODE_REJECTED}, status_code=429)
        response.headers["Cache-Control"] = "no-store"
        return response
    if not secret_ok(request.headers.get(FACE_LOGIN_HEADER)):
        return _login_code_rejected()
    try:
        payload = await request.json()
    except Exception:
        return _login_code_rejected()
    if not isinstance(payload, dict):
        return _login_code_rejected()
    code = payload.get("code")
    attempt = payload.get("attempt")
    uin = payload.get("uin")
    if not isinstance(code, str) or not isinstance(attempt, str) or not isinstance(uin, str):
        return _login_code_rejected()
    subject = uin.strip()
    try:
        accepted = redeem_code(code, subject, attempt)
    except RuntimeError:
        logger.info("Face login redeem could not read the code store")
        response = JSONResponse({"detail": "The login code could not be checked."}, status_code=503)
        response.headers["Cache-Control"] = "no-store"
        return response
    if not accepted:
        logger.info("Face login redeem rejected for %s", subject)
        return _login_code_rejected()
    lookup = get_keycloak_client().citizen_login_username(subject)
    if lookup.status == "unavailable":
        logger.info("Face login redeem could not check the realm user for %s", subject)
        response = JSONResponse({"detail": "The login code could not be checked."}, status_code=503)
        response.headers["Cache-Control"] = "no-store"
        return response
    if lookup.status != "ready" or not lookup.username:
        logger.info("Face login redeem rejected the realm user for %s", subject)
        return _login_code_rejected()
    logger.info("Face login redeem accepted for %s", subject)
    response = JSONResponse({"username": lookup.username})
    response.headers["Cache-Control"] = "no-store"
    return response


def _login_code_rejected() -> JSONResponse:
    response = JSONResponse({"detail": LOGIN_CODE_REJECTED}, status_code=401)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/login/callback")
def login_callback(request: Request, code: str = "", state: str = ""):
    """
    Exchange the authorization code and set the session cookie.

    A browser is sent to the page the login started from (/login or /id).
    Other clients still receive JSON with no access token and no jwtToken field.
    """
    try:
        result = establish_session(code, state)
    except OidcError as exc:
        if _browser(request):
            response = RedirectResponse("/login?notice=failed", status_code=302)
            response.headers["Cache-Control"] = "no-store"
            return response
        raise _http_error(exc) from exc
    if _browser(request):
        response = RedirectResponse(result.return_to, status_code=302)
        response.headers["Cache-Control"] = "no-store"
        _set_session_cookie(response, result.session_id, result.max_age)
        return response
    body: dict[str, str | bool] = {"authenticated": True, "subject": result.subject}
    if result.uin is not None:
        body["uin"] = result.uin
    response = JSONResponse(body)
    response.headers["Cache-Control"] = "no-store"
    _set_session_cookie(response, result.session_id, result.max_age)
    return response


@router.get("/login/session")
def login_session(request: Request):
    """Return the signed-in subject and uin claim when one was issued."""
    try:
        view = load_session(request.cookies.get(SESSION_COOKIE_NAME))
    except OidcError as exc:
        raise _http_error(exc) from exc
    if view is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    response = JSONResponse(view)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.get("/me")
def my_details(request: Request):
    """
    The signed-in citizen's own record from IDRepo.

    The UIN comes only from the server session, never from the request. No face
    image or match vector is returned. A staff account has no UIN: uin is null.
    """
    try:
        view = load_session(request.cookies.get(SESSION_COOKIE_NAME))
    except OidcError as exc:
        raise _http_error(exc) from exc
    if view is None:
        raise HTTPException(status_code=401, detail="Not signed in")
    uin = view.get("uin")
    body: dict[str, object] = {"uin": uin or None, "details": None}
    if uin:
        details = get_idrepo_client().get_details(uin)
        if details is None:
            raise HTTPException(status_code=404, detail="No ID with that number.")
        body["details"] = details
        # The face check runs on the Keycloak page, so My activity gets its grant here.
        try:
            body["activityToken"] = issue_grant(uin)
        except (RuntimeError, ValueError):
            logger.info("My activity grant could not be issued")
    response = JSONResponse(body)
    response.headers["Cache-Control"] = "no-store"
    return response


@router.post("/login/logout")
def login_logout(request: Request):
    """Delete the server session and clear the session cookie."""
    try:
        destroy_session(request.cookies.get(SESSION_COOKIE_NAME))
    except OidcError as exc:
        raise _http_error(exc) from exc
    response = JSONResponse({"status": "logged_out"})
    response.headers["Cache-Control"] = "no-store"
    _clear_session_cookie(response)
    return response
