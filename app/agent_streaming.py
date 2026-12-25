"""Authenticated, reconnectable SSE of actual durable AI turns and tool activity."""
import asyncio
import json
import logging
import threading
import time
from dataclasses import dataclass, field

from app.conversation_service import begin_turn, require_turn
from app.agent_conversation_service import (
    TURN_LEASE_SECONDS, AgentConversationError, execute_begun_agent_message,
)
from app.agent_tool_activity import list_tool_events
from app.transaction_manager import database_transaction
from app.gemini_streaming import MODEL_STREAM_OBSERVER

logger = logging.getLogger(__name__)
POLL_SECONDS=0.20
HEARTBEAT_SECONDS=10
MAX_STREAM_SECONDS=180
PAGE_SIZE=100
MAX_ACTIVE_STREAM_JOBS=32
_lock=threading.Lock()
_jobs={}
_handshakes=set()
_reservations=0


@dataclass
class StreamJob:
    task: asyncio.Task | None = None
    round: int = 0
    frames_received: int = 0
    state: str = "starting"
    version: int = 0
    outcome_uncertain: bool = False
    # Progress metadata is private to the owning turn. No model output.
    lock: threading.Lock = field(default_factory=threading.Lock, repr=False)

    def observe(self,state,frames):
        with self.lock:
            if state == "start":
                self.round+=1
            self.state=state
            self.frames_received=frames
            self.version+=1

    def snapshot(self):
        with self.lock:
            return self.version, {"model_round":self.round,"provider_frames_received":self.frames_received,
                                  "state":self.state}


def _reserve():
    global _reservations
    with _lock:
        if _reservations>=MAX_ACTIVE_STREAM_JOBS:
            raise AgentConversationError("Streaming agent capacity reached.")
        _reservations+=1


def _release():
    global _reservations
    with _lock:
        _reservations-=1


def lookup_job(user_id,conversation_id,turn_id):
    with _lock:
        return _jobs.get((user_id,conversation_id,turn_id))


async def _run_job(beginning,job):
    token=MODEL_STREAM_OBSERVER.set(job.observe)
    try:
        await execute_begun_agent_message(beginning,commerce_enabled=True)
    except asyncio.CancelledError:
        # The existing service owns cancellation reconciliation.
        job.outcome_uncertain=True
        raise
    except Exception as error:
        job.outcome_uncertain=True
        logger.warning("Streaming agent outcome unavailable: %s", type(error).__name__)
    finally:
        MODEL_STREAM_OBSERVER.reset(token)


def _job_done(key,job,task):
    # Consume the terminal outcome; there must be no unhandled task exception.
    if task.cancelled():
        job.outcome_uncertain=True
    else:
        try:
            if task.exception() is not None:
                job.outcome_uncertain=True
        except asyncio.CancelledError:
            job.outcome_uncertain=True
    with _lock:
        if _jobs.get(key) is job:
            del _jobs[key]
    _release()


async def _prepare(user_id,conversation_id,user_text,request_id):
    _reserve()
    handed_off=False
    try:
        # Same exact atomic authorization, idempotency and lease contract
        # as the ordinary JSON message endpoint.
        beginning=await asyncio.to_thread(begin_turn,user_id,conversation_id,user_text,request_id,TURN_LEASE_SECONDS)
        turn=beginning["turn"]
        key=(turn["user_id"],turn["conversation_id"],turn["id"])
        if not beginning["created"]:
            return beginning,lookup_job(*key)
        job=StreamJob()
        task=asyncio.create_task(_run_job(beginning,job))
        job.task=task
        with _lock:
            _jobs[key]=job
        task.add_done_callback(lambda finished:_job_done(key,job,finished))
        handed_off=True
        return beginning,job
    finally:
        if not handed_off:
            _release()


def _handshake_done(task):
    with _lock:
        _handshakes.discard(task)
    if not task.cancelled():
        task.exception()


async def begin_stream_message(user_id,conversation_id,user_text,request_id):
    # A client disconnect during the database handshake must not strand a newly
    # created turn merely because the HTTP response was cancelled.
    task=asyncio.create_task(_prepare(user_id,conversation_id,user_text,request_id))
    with _lock:
        _handshakes.add(task)
    task.add_done_callback(_handshake_done)
    return await asyncio.shield(task)


def read_stream_turn(user_id,conversation_id,turn_id):
    with database_transaction() as conn:
        return require_turn(conn,user_id,conversation_id,turn_id)


def read_snapshot(user_id,conversation_id,turn_id,after_sequence):
    # Read the turn before events. If terminal, all committed tool events
    # precede finalization; this order prevents missing the final audit event.
    turn=read_stream_turn(user_id,conversation_id,turn_id)
    events=list_tool_events(user_id,conversation_id,turn_id,PAGE_SIZE,after_sequence)
    return turn,events


def sse(event,payload,event_id=None):
    # JSON encoding escapes customer newlines; no SSE field injection.
    body=json.dumps(payload,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    prefix=f"id: {event_id}\n" if event_id is not None else ""
    return (prefix+f"event: {event}\ndata: {body}\n\n").encode("utf-8")


async def iter_turn_stream(user_id,conversation_id,turn_id,after_sequence=0,created=None,job=None):
    # Delayed import avoids a router-module import cycle. Same response
    # allowlists used by the existing authenticated HTTP JSON API.
    from app.agent_api import public_turn,public_event
    deadline=time.monotonic()+MAX_STREAM_SECONDS
    last_emit=time.monotonic()
    sent_turn=False
    last_progress=0
    try:
        while True:
            turn,events=await asyncio.to_thread(read_snapshot,user_id,conversation_id,turn_id,after_sequence)
            if not sent_turn:
                yield sse("turn",{"created":created,"turn":public_turn(turn).model_dump(mode="json")})
                sent_turn=True
                last_emit=time.monotonic()
            if job is None:
                job=lookup_job(user_id,conversation_id,turn_id)
            if job is not None:
                version,progress=job.snapshot()
                if version>last_progress:
                    yield sse("model_progress",progress)
                    last_progress=version
                    last_emit=time.monotonic()
            for event in events:
                obj=public_event(event)
                if obj.sequence<=after_sequence:
                    raise RuntimeError("Non-increasing tool event sequence.")
                after_sequence=obj.sequence
                yield sse("tool_event",obj.model_dump(mode="json"),event_id=after_sequence)
                last_emit=time.monotonic()
            if len(events)==PAGE_SIZE:
                continue
            if turn["status"] in ("COMPLETED","FAILED"):
                # The assistant message is sent only from committed, guarded
                # storage, never from speculative model tokens.
                yield sse("final",{"turn":public_turn(turn).model_dump(mode="json"),
                                   "last_sequence":after_sequence})
                return
            if job is not None and job.task is not None and job.task.done():
                # A fresh snapshot after completion may contain the final
                # committed turn. Do not misreport a just-completed job.
                fresh=await asyncio.to_thread(read_stream_turn,user_id,conversation_id,turn_id)
                if fresh["status"]!="RUNNING":
                    continue
                yield sse("paused",{"code":"TURN_OUTCOME_UNCERTAIN","turn_id":turn_id,
                                    "last_sequence":after_sequence})
                return
            now=time.monotonic()
            if now>=deadline or (turn["lease_expires_at"] is not None and turn["lease_expires_at"]<=int(time.time())):
                yield sse("paused",{"code":"RECONNECT_REQUIRED","turn_id":turn_id,
                                    "last_sequence":after_sequence})
                return
            if now-last_emit>=HEARTBEAT_SECONDS:
                yield b": heartbeat\n\n"
                last_emit=now
            await asyncio.sleep(POLL_SECONDS)
    except asyncio.CancelledError:
        # Disconnect closes this subscriber only. Never cancel or replay job.
        raise
    except Exception as error:
        logger.warning("AI stream subscriber stopped: %s",type(error).__name__)
        yield sse("error",{"code":"STREAM_UNAVAILABLE","turn_id":turn_id,
                            "last_sequence":after_sequence})
