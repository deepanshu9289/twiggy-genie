from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer

from app.security import decode_access_token
from app.user_service import get_user_by_id


# Extract JWT token from Authorization header
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="auth/login"
)


# Verify token and retrieve current customer
def get_current_user(
    token: str = Depends(oauth2_scheme)
):

    credentials_exception = HTTPException(
        status_code=401,
        detail="Invalid or expired authentication token.",
        headers={
            "WWW-Authenticate": "Bearer"
        }
    )

    payload = decode_access_token(token)

    if payload is None:
        raise credentials_exception

    user_id = payload.get("sub")

    if not user_id:
        raise credentials_exception

    user = get_user_by_id(user_id)

    if user is None:
        raise credentials_exception

    if not user["is_active"]:
        raise credentials_exception

    return user