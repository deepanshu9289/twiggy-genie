"""Real HTTP persistence and SSE tests with an isolated database; no paid API calls."""
import asyncio
import json
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock,patch
from uuid import uuid4
from fastapi.testclient import TestClient
from test_order_preview import OrderPreviewFixture
from app.api import app
from app.security import create_access_token
from app.conversation_database import create_conversation_tables
from app.agent_action_database import create_agent_action_tables
from app.conversation_service import begin_turn,get_conversation_history
from app.agent_tool_activity import start_tool_event,finish_tool_event
from app.agent_streaming import begin_stream_message,iter_turn_stream
from app.gemini_streaming import MODEL_STREAM_OBSERVER

PREFIX="/api/agent/conversations"

def parse_sse(text):
    events=[]
    for block in text.split("\n\n"):
        fields={}
        for line in block.splitlines():
            if ": " in line:
                key,value=line.split(": ",1)
                fields[key]=value
        if "event" in fields and "data" in fields:
            events.append((fields["event"],json.loads(fields["data"]),fields.get("id")))
    return events

class TestAgentStreaming(OrderPreviewFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        create_conversation_tables()
        create_agent_action_tables()
        self.client=TestClient(app)
        self.addCleanup(self.client.close)
        self.headers={"Authorization":"Bearer "+create_access_token(self.user_id)}
        self.other={"Authorization":"Bearer "+create_access_token(self.other_user_id)}
        config=patch("app.agent_conversation_service.load_ai_config",return_value=SimpleNamespace(provider="gemini",model="test-model"))
        config.start(); self.addCleanup(config.stop)
        runner=patch("app.agent_cart_planning.run_commerce_agent",new_callable=AsyncMock)
        self.runner=runner.start(); self.addCleanup(runner.stop)
        self.runner.return_value=SimpleNamespace(assistant_text="Verified answer.",model_version="test-model",input_tokens=10,output_tokens=5,latency_ms=20)
        r=self.client.post(PREFIX,json={},headers=self.headers)
        self.assertEqual(r.status_code,201,r.text)
        self.cid=r.json()["id"]

    def send(self,key=None,text="Find rice",headers=None,**extra):
        return self.client.post(f"{PREFIX}/{self.cid}/messages/stream",
                                json={"client_request_id":key or str(uuid4()),"user_text":text,**extra},
                                headers=self.headers if headers is None else headers)

    def test_complete_stream_and_private_headers(self):
        r=self.send()
        self.assertEqual(r.status_code,200,r.text)
        self.assertIn("text/event-stream",r.headers["Content-Type"])
        self.assertEqual(r.headers["Cache-Control"],"no-store")
        self.assertEqual(r.headers["X-Accel-Buffering"],"no")
        events=parse_sse(r.text)
        self.assertEqual(events[0][0],"turn")
        self.assertEqual(events[-1][0],"final")
        self.assertEqual(events[-1][1]["turn"]["assistant_text"],"Verified answer.")
        self.assertEqual(events[-1][1]["turn"]["status"],"COMPLETED")
        self.runner.assert_awaited_once()

    def test_auth_required(self):
        self.assertEqual(self.send(headers={}).status_code,401)
        self.runner.assert_not_awaited()

    def test_other_customer_rejected(self):
        self.assertEqual(self.send(headers=self.other).status_code,404)
        self.runner.assert_not_awaited()

    def test_protected_fields_rejected(self):
        self.assertEqual(self.send(endpoint="http://127.0.0.1:1").status_code,422)
        self.runner.assert_not_awaited()

    def test_duplicate_request_no_reexecution(self):
        key=str(uuid4())
        first=parse_sse(self.send(key).text)
        second=parse_sse(self.send(key).text)
        self.assertFalse(second[0][1]["created"])
        self.assertEqual(first[-1][1]["turn"]["id"],second[-1][1]["turn"]["id"])
        self.runner.assert_awaited_once()

    def test_conflicting_request_id(self):
        key=str(uuid4()); self.send(key)
        self.assertEqual(self.send(key,text="Different").status_code,409)
        self.runner.assert_awaited_once()

    def test_conflicting_active_turn(self):
        begin_turn(self.user_id,self.cid,"Existing",str(uuid4()))
        self.assertEqual(self.send().status_code,409)
        self.runner.assert_not_awaited()

    def test_actual_tool_trace_and_resume_cursor(self):
        async def runner(user_id,cid,tid,contents,endpoint=None):
            observer=MODEL_STREAM_OBSERVER.get()
            observer("start",0); observer("receiving",1)
            started=start_tool_event(user_id,cid,tid,"get_menu")
            await asyncio.sleep(0.25)
            finish_tool_event(user_id,cid,tid,started["id"],True,{"items":[{"dish_id":"D1","price":100}],"confirmation_id":"PRIVATE"},3)
            observer("complete",2)
            return SimpleNamespace(assistant_text="Menu available.",model_version="test-model",input_tokens=1,output_tokens=1,latency_ms=20)
        self.runner.side_effect=runner
        events=parse_sse(self.send().text)
        traces=[e for e in events if e[0]=="tool_event"]
        self.assertEqual([e[1]["event_type"] for e in traces],["STARTED","SUCCEEDED"])
        self.assertTrue(any(e[0]=="model_progress" and e[1]["provider_frames_received"]>0 for e in events))
        self.assertNotIn("PRIVATE",str(events))
        tid=events[-1][1]["turn"]["id"]
        url=f"{PREFIX}/{self.cid}/turns/{tid}/stream?after_sequence=1"
        replay=parse_sse(self.client.get(url,headers=self.headers).text)
        self.assertEqual([e[1]["sequence"] for e in replay if e[0]=="tool_event"],[2])
        self.assertEqual(replay[-1][0],"final")
        self.assertEqual(self.client.get(url,headers=self.other).status_code,404)
        self.runner.assert_awaited_once()

    def test_failed_response_persisted(self):
        self.runner.side_effect=RuntimeError("PRIVATE_ERROR")
        events=parse_sse(self.send().text)
        self.assertEqual(events[-1][0],"final")
        self.assertEqual(events[-1][1]["turn"]["status"],"FAILED")
        self.assertNotIn("PRIVATE_ERROR",str(events))

    def test_disconnect_does_not_cancel_job(self):
        async def scenario():
            fill=asyncio.Event()
            async def slow(*args,**kwargs):
                await fill.wait()
                return SimpleNamespace(assistant_text="Finished safely.",model_version="test-model",input_tokens=1,output_tokens=1,latency_ms=20)
            self.runner.side_effect=slow
            beginning,job=await begin_stream_message(self.user_id,self.cid,"Find rice",str(uuid4()))
            tid=beginning["turn"]["id"]
            stream=iter_turn_stream(self.user_id,self.cid,tid,created=True,job=job)
            first=await anext(stream)
            self.assertIn(b"event: turn",first)
            await stream.aclose()
            self.assertFalse(job.task.cancelled())
            fill.set()
            await asyncio.wait_for(job.task,timeout=5)
            self.assertEqual(get_conversation_history(self.user_id,self.cid)["turns"][0]["status"],"COMPLETED")
        asyncio.run(scenario())

    def test_uncertain_mutation_not_reported_failed_or_replayed(self):
        async def runner(user_id,cid,tid,contents,endpoint=None):
            start_tool_event(user_id,cid,tid,"add_to_cart")
            raise RuntimeError("unknown remote outcome")
        self.runner.side_effect=runner
        key=str(uuid4())
        events=parse_sse(self.send(key).text)
        self.assertEqual(events[-1][0],"paused")
        self.assertEqual(events[-1][1]["code"],"TURN_OUTCOME_UNCERTAIN")
        self.assertEqual(get_conversation_history(self.user_id,self.cid)["turns"][0]["status"],"RUNNING")
        self.runner.assert_awaited_once()

    def test_json_endpoint_still_works_without_stream_observer(self):
        async def runner(*args,**kwargs):
            self.assertIsNone(MODEL_STREAM_OBSERVER.get())
            return SimpleNamespace(assistant_text="Normal JSON.",model_version="test-model",input_tokens=1,output_tokens=1,latency_ms=5)
        self.runner.side_effect=runner
        r=self.client.post(f"{PREFIX}/{self.cid}/messages",json={"user_text":"Hi","client_request_id":str(uuid4())},headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["turn"]["assistant_text"],"Normal JSON.")

if __name__=="__main__":unittest.main(verbosity=2)
