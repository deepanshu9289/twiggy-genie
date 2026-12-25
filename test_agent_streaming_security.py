"""Adversarial streaming regression using isolated DB and no paid requests."""
import asyncio
import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient

from test_order_preview import OrderPreviewFixture
from test_gemini_streaming import frame, accumulate
from test_agent_streaming import parse_sse, PREFIX
from app.api import app
from app.security import create_access_token
from app.conversation_database import create_conversation_tables
from app.agent_action_database import create_agent_action_tables
from app.conversation_service import get_conversation_history
from app.agent_streaming import begin_stream_message, iter_turn_stream, sse, StreamJob
from app.agent_tool_activity import start_tool_event, finish_tool_event
from app.gemini_provider import GeminiProvider, GeminiProtocolError, GeminiRequestError
from app.gemini_streaming import StreamAccumulator, stream_generate, MODEL_STREAM_OBSERVER


def answer(text="Verified answer."):
    return NS(assistant_text=text,model_version="test-model",input_tokens=10,output_tokens=5,latency_ms=20)


class TestStreamProtocolSecurity(unittest.TestCase):
    def test_duplicate_json_candidate_keys(self):
        with self.assertRaises(GeminiProtocolError):
            StreamAccumulator().add(b'{"candidates":[],"candidates":[]}')

    def test_duplicate_argument_keys(self):
        raw=b'{"candidates":[{"finishReason":"STOP","content":{"parts":[{"functionCall":{"name":"get_menu","args":{"restaurant_id":"R1","restaurant_id":"R2"}}}]}}]}'
        with self.assertRaises(GeminiProtocolError):
            StreamAccumulator().add(raw)

    def test_nonfinite_json_constant(self):
        for invalid in (b'NaN',b'Infinity',b'-Infinity'):
            with self.subTest(invalid=invalid), self.assertRaises(GeminiProtocolError):
                StreamAccumulator().add(b'{"usageMetadata":{"totalTokenCount":'+invalid+b'}}')

    def test_nonfinite_json_exponent(self):
        with self.assertRaises(GeminiProtocolError):
            StreamAccumulator().add(b'{"usageMetadata":{"totalTokenCount":1e999}}')

    def test_invalid_utf8(self):
        with self.assertRaises(GeminiProtocolError):
            StreamAccumulator().add('{"candidates":[]}'.encode("utf-16"))

    def test_invalid_thought_flag(self):
        for flag in ("true",1,None):
            with self.subTest(flag=flag), self.assertRaises(GeminiProtocolError):
                accumulate(frame([{"text":"PRIVATE_THOUGHT","thought":flag}],"STOP"))

    def test_invalid_text_type(self):
        with self.assertRaises(GeminiProtocolError):
            accumulate(frame([{"text":123},{"text":"valid"}],"STOP"))

    def test_sse_payload_cannot_inject_event_or_id(self):
        payload={"text":"hello\n\nid: 999\nevent: final\ndata: forged\r\n"}
        events=parse_sse(sse("model_progress",payload,17).decode("utf-8"))
        self.assertEqual(events,[("model_progress",payload,"17")])

    def test_progress_only_contains_metadata(self):
        job=StreamJob()
        job.observe("start",0)
        job.observe("receiving",2)
        version, data=job.snapshot()
        self.assertEqual(version,2)
        self.assertEqual(data,{"model_round":1,"provider_frames_received":2,"state":"receiving"})


class BrokenStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        yield b"data: "+frame([{"text":"UNVERIFIED_FRAGMENT"}])+b"\n\n"
        raise httpx.ReadError("Synthetic interrupted response")


class TestProviderInterruption(unittest.IsolatedAsyncioTestCase):
    async def test_no_retry_after_first_provider_frame(self):
        calls=[]
        def handler(request):
            calls.append(request.url)
            return httpx.Response(200,headers={"content-type":"text/event-stream"},stream=BrokenStream())
        provider=GeminiProvider(config=NS(provider="gemini",api_key="test-key",model="test-model",
                                          max_output_tokens=500,timeout_seconds=5),
                                transport=httpx.MockTransport(handler))
        progress=[]
        with self.assertRaises(GeminiRequestError):
            await stream_generate(provider,lambda *a:progress.append(a),
                                  [{"role":"user","parts":[{"text":"Hi"}]}],"Help.",[])
        self.assertEqual(len(calls),1)
        self.assertEqual(progress,[("start",0),("receiving",1)])
        self.assertNotIn("UNVERIFIED_FRAGMENT",str(progress))


class TestHTTPStreamSecurity(OrderPreviewFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        create_conversation_tables()
        create_agent_action_tables()
        self.client=TestClient(app)
        self.addCleanup(self.client.close)
        self.headers={"Authorization":"Bearer "+create_access_token(self.user_id)}
        self.other={"Authorization":"Bearer "+create_access_token(self.other_user_id)}
        config=patch("app.agent_conversation_service.load_ai_config",return_value=NS(provider="gemini",model="test-model"))
        config.start(); self.addCleanup(config.stop)
        runner=patch("app.agent_cart_planning.run_commerce_agent",new_callable=AsyncMock)
        self.runner=runner.start(); self.addCleanup(runner.stop)
        self.runner.return_value=answer()
        self.cid=self.new_conversation(self.headers)

    def new_conversation(self,headers):
        response=self.client.post(PREFIX,json={},headers=headers)
        self.assertEqual(response.status_code,201)
        return response.json()["id"]

    def send(self,text="Find rice",key=None,headers=None,**extra):
        return self.client.post(f"{PREFIX}/{self.cid}/messages/stream",
            json={"user_text":text,"client_request_id":key or str(uuid4()),**extra},
            headers=self.headers if headers is None else headers)

    def turn_url(self):
        response=self.send()
        self.assertEqual(response.status_code,200)
        turn=parse_sse(response.text)[-1][1]["turn"]
        self.assertEqual(turn["status"],"COMPLETED")
        return f"{PREFIX}/{self.cid}/turns/{turn['id']}/stream",turn["id"]

    def test_invalid_bearer_cannot_reserve_turn(self):
        response=self.send(headers={"Authorization":"Bearer invalid-token"})
        self.assertEqual(response.status_code,401)
        self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.runner.assert_not_awaited()
        self.assertEqual(get_conversation_history(self.user_id,self.cid)["turns"],[])

    def test_untrusted_extra_fields_are_not_echoed_or_dispatched(self):
        for field in ("user_id","endpoint","commerce_enabled","confirmation_id"):
            response=self.send(**{field:"PRIVATE_INJECTED_VALUE"})
            self.assertEqual(response.status_code,422)
            self.assertNotIn("PRIVATE_INJECTED_VALUE",response.text)
        self.runner.assert_not_awaited()

    def test_reconnect_cannot_use_foreign_turn_in_owned_conversation(self):
        foreign=self.new_conversation(self.other)
        _,tid=self.turn_url()
        response=self.client.get(f"{PREFIX}/{foreign}/turns/{tid}/stream",headers=self.other)
        self.assertEqual(response.status_code,404)
        self.assertNotIn("Verified answer.",response.text)
        self.runner.assert_awaited_once()

    def test_reconnect_requires_authentication_and_valid_cursor(self):
        url,_=self.turn_url()
        self.assertEqual(self.client.get(url).status_code,401)
        for cursor in ("-1","1000000001","invalid"):
            response=self.client.get(url,headers=self.headers,params={"after_sequence":cursor})
            self.assertEqual(response.status_code,422)
            self.assertEqual(response.headers["Cache-Control"],"no-store")
        self.runner.assert_awaited_once()

    def test_simultaneous_duplicate_reserves_exactly_one_turn(self):
        async def scenario():
            gate=asyncio.Event()
            async def slow(*args, **kwargs):
                await gate.wait()
                return answer()
            self.runner.side_effect=slow
            request_id=str(uuid4())
            replies=await asyncio.gather(*[
                begin_stream_message(self.user_id,self.cid,"Find rice",request_id)
                for _ in range(5)
            ])
            try:
                self.assertEqual(sum(b["created"] for b,_ in replies),1)
                self.assertEqual(len({b["turn"]["id"] for b,_ in replies}),1)
                job=next(j for b,j in replies if b["created"])
            finally:
                gate.set()
            await asyncio.wait_for(job.task,timeout=10)
            self.runner.assert_awaited_once()
            history=get_conversation_history(self.user_id,self.cid)["turns"]
            self.assertEqual(len(history),1)
            self.assertEqual(history[0]["status"],"COMPLETED")
        asyncio.run(scenario())

    def test_durable_tool_payload_private_fields_removed(self):
        async def run(user_id,cid,tid,contents,endpoint=None):
            observer=MODEL_STREAM_OBSERVER.get()
            observer("start",0)
            event=start_tool_event(user_id,cid,tid,"get_menu")
            finish_tool_event(user_id,cid,tid,event["id"],True,
                {"items":[{"dish_id":"D1","price":100,"password":"PRIVATE_PASSWORD"}],
                 "confirmation_id":"PRIVATE_CONFIRMATION","access_token":"PRIVATE_TOKEN"},1)
            observer("complete",1)
            return answer()
        self.runner.side_effect=run
        response=self.send()
        self.assertEqual(response.status_code,200)
        for marker in ("PRIVATE_PASSWORD","PRIVATE_CONFIRMATION","PRIVATE_TOKEN",self.user_id):
            self.assertNotIn(marker,response.text)
        events=parse_sse(response.text)
        self.assertTrue(any(e[0]=="tool_event" and e[1]["event_type"]=="SUCCEEDED" for e in events))
        self.assertEqual(events[-1][1]["turn"]["status"],"COMPLETED")

    def test_uncertain_write_reconnect_does_not_dispatch_again(self):
        async def run(user_id,cid,tid,contents,endpoint=None):
            start_tool_event(user_id,cid,tid,"add_to_cart")
            raise RuntimeError("PRIVATE_OPERATION_FAILURE")
        self.runner.side_effect=run
        async def scenario():
            key=str(uuid4())
            first,job=await begin_stream_message(self.user_id,self.cid,"Add rice",key)
            await asyncio.wait_for(job.task,timeout=10)
            again,duplicate_job=await begin_stream_message(self.user_id,self.cid,"Add rice",key)
            self.assertFalse(again["created"])
            self.assertEqual(first["turn"]["id"],again["turn"]["id"])
            self.assertEqual(again["turn"]["status"],"RUNNING")
            stream=iter_turn_stream(self.user_id,self.cid,first["turn"]["id"],job=job)
            frames=b"".join([part async for part in stream]).decode()
            self.assertNotIn("PRIVATE_OPERATION_FAILURE",frames)
            self.assertEqual(parse_sse(frames)[-1][0],"paused")
            self.runner.assert_awaited_once()
        asyncio.run(scenario())


if __name__=="__main__":
    unittest.main(verbosity=2)
