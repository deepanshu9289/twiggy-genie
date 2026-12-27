// Strict, incremental parsing of Twiggy Genie's actual SSE event contract.
// No HTML injection, no speculative assistant text, no automatic retries.
export class SSEParser {
  constructor(onEvent) { this.onEvent=onEvent; this.pending=""; this.fields=[]; this.size=0; }
  line(line) {
    if (line.endsWith("\r")) line=line.slice(0,-1);
    if (!line) {
      if (!this.fields.length) return;
      let event=null,id=null; const data=[];
      for (const [key,value] of this.fields) {
        if (key==="event") { if(event!==null) throw Error("Duplicate event"); event=value; }
        if (key==="id") { if(id!==null) throw Error("Duplicate id"); id=value; }
        if (key==="data") data.push(value);
      }
      this.fields=[]; this.size=0;
      if (event===null || !data.length) throw Error("Incomplete event");
      const payload=JSON.parse(data.join("\n"));
      if (!payload || typeof payload!=="object" || Array.isArray(payload)) throw Error("Invalid event");
      this.onEvent({event,id,payload}); return;
    }
    if (line.startsWith(":")) return;
    const i=line.indexOf(":"); if(i<0) return;
    const key=line.slice(0,i); let value=line.slice(i+1);
    if(value.startsWith(" ")) value=value.slice(1);
    if (["event","data","id"].includes(key)) {
      this.size+=line.length; if(this.size>262144) throw Error("Event too large");
      this.fields.push([key,value]);
    }
  }
  feed(text) {
    this.pending+=text;
    const lines=this.pending.split("\n");
    this.pending=lines.pop();
    if(this.pending.length>262144) throw Error("Event too large");
    for(const line of lines) this.line(line);
  }
  finish() {
    // A truncated SSE event is never treated as terminal.
    if(this.pending || this.fields.length) throw Error("Interrupted event");
  }
}

export async function readSSE(response, onEvent) {
  if(!response.ok || !response.headers.get("content-type")?.toLowerCase().startsWith("text/event-stream") || !response.body)
    throw Error("Streaming response unavailable");
  const reader=response.body.getReader();
  const decoder=new TextDecoder("utf-8",{fatal:true});
  const parser=new SSEParser(onEvent);
  try {
    while(true) {
      const {done,value}=await reader.read(); if(done) break;
      parser.feed(decoder.decode(value,{stream:true}));
    }
    parser.feed(decoder.decode());
    parser.finish();
  } finally {
    try { await reader.cancel(); } catch(_) { /* already closed */ }
    reader.releaseLock();
  }
}
