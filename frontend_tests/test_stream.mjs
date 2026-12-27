import test from "node:test";
import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
const source=await readFile(new URL("../frontend/stream.js",import.meta.url),"utf8");
const {SSEParser,readSSE}=await import("data:text/javascript;base64,"+Buffer.from(source).toString("base64"));

test("split SSE frames and unicode",()=>{
  const events=[];const p=new SSEParser(e=>events.push(e));
  const raw='event: turn\r\ndata: {"text":"पनीर"}\r\n\r\n';
  for(const c of raw)p.feed(c);p.finish();
  assert.deepEqual(events,[{event:"turn",id:null,payload:{text:"पनीर"}}]);
});
test("heartbeat ignored",()=>{
  const p=new SSEParser(()=>assert.fail());p.feed(": heartbeat\n\n");p.finish();
});
test("truncated final not accepted",()=>{
  const p=new SSEParser(()=>assert.fail());p.feed('event: final\ndata: {"turn":{}}\n');
  assert.throws(()=>p.finish());
});
test("newline payload does not create extra events",()=>{
  const events=[];const p=new SSEParser(e=>events.push(e));
  p.feed('event: turn\ndata: '+JSON.stringify({text:"hello\nevent: final\nid: 5"})+'\n\n');
  p.finish();assert.equal(events.length,1);assert.equal(events[0].payload.text,"hello\nevent: final\nid: 5");
});
test("duplicate ids and malformed JSON rejected",()=>{
  for(const frame of ['id: 1\nid: 2\nevent: tool_event\ndata: {}\n\n','event: final\ndata: not-json\n\n']){
    const p=new SSEParser(()=>assert.fail());assert.throws(()=>p.feed(frame));
  }
});
test("oversized event rejected",()=>{
  const p=new SSEParser(()=>assert.fail());assert.throws(()=>p.feed("data: "+"x".repeat(262145)+"\n"));
});
test("actual readable stream, split UTF8 bytes",async()=>{
  const bytes=new TextEncoder().encode('event: final\ndata: {"text":"पनीर"}\n\n');const got=[];
  const response=new Response(new ReadableStream({start(c){for(const b of bytes)c.enqueue(Uint8Array.of(b));c.close();}}),{headers:{"content-type":"text/event-stream"}});
  await readSSE(response,e=>got.push(e));assert.equal(got[0].payload.text,"पनीर");
});
test("wrong content type rejected",async()=>{
  await assert.rejects(readSSE(new Response("{}"),()=>assert.fail()));
});
