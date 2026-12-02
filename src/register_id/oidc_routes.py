"""Citizen and staff Keycloak login routes. Responses carry a session id, not a Keycloak access token."""

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse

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
    destroy_session,
)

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


def _set_session_cookie(response: JSONResponse, session_id: str, max_age: int) -> None:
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
def login_start():
    """Redirect the browser to the Keycloak authorization endpoint."""
    try:
        authorization_url = begin_authorization()
    except OidcError as exc:
        raise _http_error(exc) from exc
    return RedirectResponse(authorization_url, status_code=302)


@router.get("/desk/login/start")
def desk_login_start(return_to: str = "/desk"):
    """Redirect staff to Keycloak. They sign in with username (email) and password there."""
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
    """Exchange the staff code, set the desk cookie, and return to /desk or /admin."""
    if not code:
        remembered = request.cookies.get(DESK_RETURN_COOKIE_NAME)
        target = remembered if remembered in {"/desk", "/admin"} else "/desk"
        response = _desk_redirect("/desk?notice=failed" if error else target)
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
def desk_logout(request: Request, return_to: str = "/desk"):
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


@router.get("/login/callback")
def login_callback(code: str = "", state: str = ""):
    """
    Exchange the authorization code and set the session cookie.

    The JSON body has no access token and no jwtToken field.
    """
    try:
        result = establish_session(code, state)
    except OidcError as exc:
        raise _http_error(exc) from exc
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
