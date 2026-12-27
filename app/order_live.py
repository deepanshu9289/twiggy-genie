"""Authenticated, read-only SSE snapshots of persisted simulated order states."""
import asyncio
import json
import time
from collections import Counter
from fastapi import HTTPException
from app.security import decode_access_token
from app.profile_service import ensure_active_profile_customer
from app.transaction_manager import database_transaction
from app.order_tracking import ORDER_STATUSES, TERMINAL_STATUSES, get_order_status_history
from app.order_service import OrderDataIntegrityError

POLL_SECONDS = 2
HEARTBEAT_SECONDS = 8
STREAM_SECONDS = 45
MAX_ACTIVE = 20
MAX_TERMINAL = 5
MAX_CONNECTIONS = 64
MAX_PER_CUSTOMER = 2
_connections = Counter()

def read_snapshot(user_id, token):
    payload = decode_access_token(token)
    if payload is None or payload.get("sub") != user_id:
        raise HTTPException(401)
    with database_transaction() as conn:
        user_id = ensure_active_profile_customer(conn,user_id)
        active = conn.execute("""
            SELECT id,status FROM orders WHERE user_id=?
            AND status NOT IN ('DELIVERED','CANCELLED')
            ORDER BY updated_at DESC,id DESC LIMIT ?
        """,(user_id,MAX_ACTIVE)).fetchall()
        total = conn.execute("""
            SELECT COUNT(*) FROM orders WHERE user_id=?
            AND status NOT IN ('DELIVERED','CANCELLED')
        """,(user_id,)).fetchone()[0]
        recent = conn.execute("""
            SELECT id,status FROM orders WHERE user_id=?
            AND status IN ('DELIVERED','CANCELLED')
            ORDER BY updated_at DESC,id DESC LIMIT ?
        """,(user_id,MAX_TERMINAL)).fetchall()
        result=[]
        for row in [*active,*recent]:
            history=get_order_status_history(conn,row["id"])
            statuses=[entry["status"] for entry in history]
            valid=[*ORDER_STATUSES]
            if row["status"]=="CANCELLED":
                valid=valid[:2]
                expected=valid[:len(statuses)-1]+["CANCELLED"]
                consistent=len(statuses) in (2,3) and statuses==expected
            else:
                consistent=(row["status"] in valid and statuses==valid[:valid.index(row["status"])+1])
            if not consistent:
                raise OrderDataIntegrityError("Invalid order status history")
            result.append({"order_id":row["id"],"status":row["status"],"history":history})
        return {"user_id":user_id,"order_mode":"simulation","active_count":total,"orders":result}

def event(name, value):
    return ("event: "+name+"\ndata: "+json.dumps(value,ensure_ascii=True,separators=(",",":"))+"\n\n")

async def iter_order_updates(user_id, token, request):
    # No connection count is reserved before the response generator starts.
    if sum(_connections.values())>=MAX_CONNECTIONS or _connections[user_id]>=MAX_PER_CUSTOMER:
        yield event("unavailable",{"code":"BUSY"})
        return
    _connections[user_id]+=1
    try:
        end=time.monotonic()+STREAM_SECONDS
        last=None
        heartbeat=0
        while time.monotonic()<end and not await request.is_disconnected():
            try:
                snapshot=await asyncio.to_thread(read_snapshot,user_id,token)
            except HTTPException as exc:
                yield event("unavailable",{"code":"AUTH_REQUIRED" if exc.status_code==401 else "UNAVAILABLE"})
                return
            except Exception as exc:
                from app.profile_service import (InvalidProfileCustomerError,ProfileCustomerNotFoundError,InactiveProfileCustomerError)
                auth_failure=isinstance(exc,(InvalidProfileCustomerError,ProfileCustomerNotFoundError,InactiveProfileCustomerError))
                yield event("unavailable",{"code":"AUTH_REQUIRED" if auth_failure else "UNAVAILABLE"})
                return
            now=time.monotonic()
            if snapshot!=last:
                last=snapshot
                heartbeat=now
                yield event("orders",snapshot)
            elif now-heartbeat>=HEARTBEAT_SECONDS:
                heartbeat=now
                yield event("heartbeat",{})
            await asyncio.sleep(POLL_SECONDS)
    finally:
        _connections[user_id]-=1
        if _connections[user_id]==0:
            del _connections[user_id]
