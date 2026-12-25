import json
import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
import httpx

from app.gemini_provider import GeminiProvider, GeminiProtocolError, GeminiRequestError
from app.gemini_streaming import SSEDecoder, StreamAccumulator, stream_generate, generate_for_agent, MODEL_STREAM_OBSERVER


def frame(parts=None,finish=None,usage=None):
    value={}
    if parts is not None or finish is not None:
        candidate={"index":0}
        if parts is not None: candidate["content"]={"role":"model","parts":parts}
        if finish is not None: candidate["finishReason"]=finish
        value["candidates"]=[candidate]
    if usage is not None: value["usageMetadata"]=usage
    return json.dumps(value,ensure_ascii=False).encode()

def accumulate(*frames,tools=()):
    acc=StreamAccumulator()
    for f in frames: acc.add(f)
    return acc.response(tools)

class TestStreamParser(unittest.TestCase):
    def test_split_utf8_and_crlf(self):
        decoder=SSEDecoder()
        raw=b"data: "+frame([{"text":"पनीर"}],"STOP")+b"\r\n\r\n"
        got=[]
        for byte in raw: got.extend(decoder.feed(bytes([byte])))
        got.extend(decoder.finish())
        self.assertEqual(accumulate(*got).text,"पनीर")

    def test_multiple_data_lines(self):
        decoder=SSEDecoder()
        self.assertEqual(list(decoder.feed(b": hi\ndata: {\ndata: }\n\n")),[b"{\n}"])

    def test_deltas_and_usage_cumulative(self):
        result=accumulate(frame([{"text":"Hello "}],usage={"promptTokenCount":10}),
                          frame([{"text":"world"}],"STOP",{"promptTokenCount":10,"candidatesTokenCount":3,"totalTokenCount":13}))
        self.assertEqual(result.text,"Hello world")
        self.assertEqual(result.usage.input_tokens,10)
        self.assertEqual(result.usage.output_tokens,3)

    def test_thought_signature_preserved_without_exposing_thought(self):
        sign={"functionCall":{"name":"get_menu","args":{"restaurant_id":"R1"},"id":"call1"},"thoughtSignature":"opaque"}
        result=accumulate(frame([{"thought":True,"text":"private"}]),frame([sign],"STOP"),tools=["get_menu"])
        self.assertEqual(result.text,"")
        self.assertEqual(result.model_content["parts"][-1],sign)
        self.assertEqual(result.function_calls[0].call_id,"call1")

    def test_missing_stop(self):
        with self.assertRaises(GeminiProtocolError): accumulate(frame([{"text":"unfinished"}]))

    def test_blocked_finish(self):
        with self.assertRaises(GeminiProtocolError): accumulate(frame([{"text":"blocked"}],"SAFETY"))

    def test_unapproved_function(self):
        with self.assertRaises(GeminiProtocolError):
            accumulate(frame([{"functionCall":{"name":"clear_cart","args":{}}}],"STOP"),tools=["get_menu"])

    def test_partial_function_arguments_rejected(self):
        with self.assertRaises(GeminiProtocolError):
            accumulate(frame([{"functionCall":{"name":"get_menu","willContinue":True,"args":{}}}],"STOP"),tools=["get_menu"])

    def test_unknown_json_error(self):
        with self.assertRaises(GeminiProtocolError): accumulate(b'{"error":{"message":"private"}}')

    def test_content_after_stop(self):
        with self.assertRaises(GeminiProtocolError):
            accumulate(frame([{"text":"first"}],"STOP"),frame([{"text":"later"}]))

    def test_size_limit(self):
        from app.gemini_provider import MAX_RESPONSE_BYTES
        with self.assertRaises(GeminiProtocolError): list(SSEDecoder().feed(b"x"*(MAX_RESPONSE_BYTES+1)))

class Bytes(httpx.AsyncByteStream):
    def __init__(self,frames): self.frames=frames
    async def __aiter__(self):
        for f in self.frames: yield b"data: "+f+b"\n\n"

class TestProviderStreaming(unittest.IsolatedAsyncioTestCase):
    def make_provider(self,handler):
        config=NS(provider="gemini",api_key="test-key",model="test-model",max_output_tokens=500,timeout_seconds=5)
        return GeminiProvider(config=config,transport=httpx.MockTransport(handler))

    async def test_real_sse_transport_url_and_metadata_only(self):
        def handler(request):
            self.assertIn(":streamGenerateContent?alt=sse",str(request.url))
            self.assertEqual(request.headers["Accept"],"text/event-stream")
            self.assertEqual(request.headers["x-goog-api-key"],"test-key")
            return httpx.Response(200,headers={"content-type":"text/event-stream"},
                                  stream=Bytes([frame([{"text":"Hello "}]),frame([{"text":"world"}],"STOP")]))
        progress=[]
        result=await stream_generate(self.make_provider(handler),lambda state,n:progress.append((state,n)),
                    [{"role":"user","parts":[{"text":"Hello"}]}],"Be helpful.",[])
        self.assertEqual(result.text,"Hello world")
        self.assertEqual(progress,[("start",0),("receiving",1),("receiving",2),("complete",2)])
        self.assertNotIn("Hello",str(progress))

    async def test_provider_http_error(self):
        provider=self.make_provider(lambda r:httpx.Response(401))
        with self.assertRaises(GeminiRequestError):
            await stream_generate(provider,lambda *a:None,[{"role":"user","parts":[{"text":"Hi"}]}],"Help.",[])

    async def test_wrong_content_type(self):
        provider=self.make_provider(lambda r:httpx.Response(200,json={"unexpected":True}))
        with self.assertRaises(GeminiProtocolError):
            await stream_generate(provider,lambda *a:None,[{"role":"user","parts":[{"text":"Hi"}]}],"Help.",[])

    async def test_non_streaming_workflow_preserved(self):
        provider=NS(generate=AsyncMock(return_value="normal"))
        self.assertEqual(await generate_for_agent(provider,contents=[]),"normal")
        provider.generate.assert_awaited_once_with(contents=[])

if __name__=="__main__":unittest.main(verbosity=2)
