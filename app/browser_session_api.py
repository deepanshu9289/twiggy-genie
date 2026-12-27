"""Same-origin browser login, restoration and logout; ordinary OAuth/MCP stays bearer-only."""
import sqlite3
import time
from urllib.parse import urlsplit

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.security import OAuth2PasswordRequestForm

from app.browser_session_store import cookie_id, start_browser_session, active_session, revoke_browser_session
from app.mcp_security import MCP_PUBLIC_BASE_URL
from app.security import JWT_SECRET_KEY, JWT_ALGORITHM, ACCESS_TOKEN_EXPIRE_MINUTES
from app.user_service import authenticate_user

browser_session_router = APIRouter(prefix="/session", include_in_schema=False)
PRIVATE = {"Cache-Control":"no-store", "Pragma":"no-cache"}
SECURE = urlsplit(MCP_PUBLIC_BASE_URL).scheme == "https"
COOKIE = "__Secure-twiggy-browser" if SECURE else "twiggy-local-browser"
COOKIE_PATH = "/ui/session"


def ensure_browser_origin(request):
    # Custom header and exact configured Origin protect these cookie endpoints from CSRF.
    if request.headers.get("X-Twiggy-Browser") != "1" or request.headers.get("Origin") != MCP_PUBLIC_BASE_URL:
        raise HTTPException(403,"Invalid browser request origin.",headers=PRIVATE)


def browser_token(user_id, sid, expires):
    return {"access_token": jwt.encode({"sub":user_id,"iat":int(time.time()),"exp":expires,
        "type":"access","browser_session_id":sid},JWT_SECRET_KEY,algorithm=JWT_ALGORITHM), "token_type":"bearer"}


def unavailable(exc):
    return HTTPException(503,"Browser session service temporarily unavailable.",headers=PRIVATE)


@browser_session_router.post("/login")
def browser_login(request:Request,response:Response,form_data:OAuth2PasswordRequestForm=Depends()):
    ensure_browser_origin(request)
    try:
        user=authenticate_user(email=form_data.username,password=form_data.password)
        if user is None:
            raise HTTPException(401,"Invalid email or password.",headers=PRIVATE)
        secret,sid,expires=start_browser_session(user['id'],ACCESS_TOKEN_EXPIRE_MINUTES,request.cookies.get(COOKIE))
    except sqlite3.Error as exc:
        raise unavailable(exc) from None
    response.headers.update(PRIVATE)
    response.set_cookie(COOKIE,secret,httponly=True,secure=SECURE,samesite="strict",path=COOKIE_PATH,
                        max_age=max(0,expires-int(time.time())))
    return browser_token(user['id'],sid,expires)


@browser_session_router.post("/restore")
def browser_restore(request:Request,response:Response):
    ensure_browser_origin(request)
    sid=cookie_id(request.cookies.get(COOKIE))
    try:
        session=active_session(sid)
    except sqlite3.Error as exc:
        raise unavailable(exc) from None
    if session is None:
        raise HTTPException(401,"No valid browser session.",headers=PRIVATE)
    response.headers.update(PRIVATE)
    return browser_token(session['user_id'],sid,session['expires_at'])


@browser_session_router.post("/logout")
def browser_logout(request:Request,response:Response):
    ensure_browser_origin(request)
    try:
        revoke_browser_session(request.cookies.get(COOKIE))
    except sqlite3.Error as exc:
        raise unavailable(exc) from None
    response.headers.update(PRIVATE)
    response.delete_cookie(COOKIE,path=COOKIE_PATH,secure=SECURE,httponly=True,samesite="strict")
    return {"status":"signed_out"}
