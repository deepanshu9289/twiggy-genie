"""Private account settings endpoint. No client-supplied customer ID."""
import sqlite3
from typing import Literal
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, ConfigDict, SecretStr
from app.auth_dependency import get_current_user
from app.account_deletion import AccountDeletionError, delete_customer_account

account_settings_router=APIRouter(prefix="/auth",tags=["Account Settings"])

class DeleteAccountRequest(BaseModel):
    model_config=ConfigDict(extra="forbid")
    password: SecretStr
    confirmation: Literal["DELETE"]

class DeleteAccountResponse(BaseModel):
    status: Literal["deleted"]
    message: str

@account_settings_router.post("/account/delete",response_model=DeleteAccountResponse)
def delete_account_endpoint(request: DeleteAccountRequest,response: Response,current_user:dict=Depends(get_current_user)):
    response.headers["Cache-Control"]="no-store"
    try:
        return delete_customer_account(current_user["id"],request.password.get_secret_value(),request.confirmation)
    except AccountDeletionError as error:
        headers={"Cache-Control":"no-store"}
        if error.status==401:headers["WWW-Authenticate"]="Bearer"
        raise HTTPException(status_code=error.status,detail=str(error),headers=headers) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503,detail="Account deletion could not be confirmed; database change rolled back if uncommitted.",
                            headers={"Cache-Control":"no-store"}) from None
