import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
const src=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const block=src.split("// TWIGGY VOICE START")[1].split("// TWIGGY VOICE END")[0];
const talk=src.split("// TWIGGY TALK MODE DISPATCH START")[1].split("// TWIGGY TALK MODE DISPATCH END")[0];
function fixture({supported=true,secure=true,consent=true,voices=[{lang:"en-IN",localService:true},{lang:"hi-IN",localService:true}]}={}){
  const elements=new Map(),instances=[],played=[],timers=new Map();let nextId=0,cancelled=0,asked=0,sent=0;
  const $=id=>{if(!elements.has(id))elements.set(id,{value:"",textContent:"",attrs:{},hidden:false,disabled:false,focus(){},requestSubmit(){sent++},setAttribute(k,v){this.attrs[k]=v},addEventListener(k,f){this[k]=f}});return elements.get(id)};
  $("voice-language").value="en-IN";
  class Recognition{constructor(){instances.push(this)}start(){this.started=true;this.onstart?.()}stop(){this.stopped=true}abort(){this.aborted=true}}
  class Utterance{constructor(text){this.text=text}}
  const window={isSecureContext:secure,SpeechRecognition:supported?Recognition:undefined,confirm(){asked++;return consent},
    speechSynthesis:{getVoices:()=>voices,speak:u=>played.push(u),cancel:()=>cancelled++},SpeechSynthesisUtterance:Utterance};
  const state={token:"fixture",generation:1,cid:"c",busy:false,loading:false,pending:null,turns:new Map()};
  const c=vm.createContext({window,document:{addEventListener(){}},state,currentPanel:"chat",$,
    canUse:e=>e===state.generation&&!!state.token,setText:(id,v)=>{$(id).textContent=v},show:(id,v)=>{$(id).hidden=!v},
    setTimeout:fn=>{const id=++nextId;timers.set(id,fn);return id},clearTimeout:id=>timers.delete(id)});
  vm.runInContext(block+talk,c);return {c,$,state,instances,played,timers,window,get sent(){return sent},get asked(){return asked},get cancelled(){return cancelled}};
}
function run(f,js){return vm.runInContext(js,f.c);}
function result(text,final=true){const r=[{transcript:text}];r.isFinal=final;return {results:[r]};}
function reply(f,text="Paneer is available.",status="COMPLETED"){
  const entry={speechButton:f.$("reply-button")},turn={id:"t",conversation_id:"c",status,assistant_text:text};
  f.state.turns.set("t",entry);f.c.entry=entry;f.c.turn=turn;
  run(f,"attachReplyVoice(entry,turn)");
  return {entry,turn};
}
test("recognition requires consent and explicit user start",()=>{const f=fixture({consent:false});run(f,"voiceMicClick()");assert.equal(f.instances.length,0);assert.equal(f.asked,1);});
test("unsupported browser and insecure context retain typing",()=>{for(const opts of [{supported:false},{secure:false}]){const f=fixture(opts);assert.equal(f.$("voice-mic").disabled,true);run(f,"voiceMicClick()");assert.equal(f.instances.length,0);}});
test("Hindi recognition appends final transcript to draft without dispatch",()=>{const f=fixture();f.$("voice-language").value="hi-IN";f.$("message-input").value="Please";run(f,"voiceMicClick()");const r=f.instances[0];assert.equal(r.lang,"hi-IN");assert.equal(r.continuous,false);r.onresult(result("पनीर दिखाओ",false));r.onresult(result("पनीर दिखाओ"));assert.equal(f.$("message-input").value,"Please");r.onend();assert.equal(f.$("message-input").value,"Please पनीर दिखाओ");assert.equal(f.state.pending,null);assert.match(f.$("voice-status").textContent,/Review and edit/);});
test("manual draft edit is preserved",()=>{const f=fixture();run(f,"voiceMicClick()");const r=f.instances[0];r.onresult(result("add paneer"));f.$("message-input").value="typed change";r.onend();assert.equal(f.$("message-input").value,"typed change");});
test("stop button waits for final recognition",()=>{const f=fixture();run(f,"voiceMicClick();voiceMicClick()");const r=f.instances[0];assert.equal(r.stopped,true);r.onresult(result("yes"));r.onend();assert.equal(f.$("message-input").value,"yes");assert.equal(f.state.pending,null);});
test("signout and late callback cannot modify the next account",()=>{const f=fixture();run(f,"voiceMicClick()");const r=f.instances[0];f.state.generation++;run(f,"stopAllVoice(true)");r.onresult(result("yes"));r.onend();assert.equal(r.aborted,true);assert.equal(f.$("message-input").value,"");assert.equal(f.state.pending,null);assert.equal(run(f,"voiceState.consented"),false);});
test("navigation and busy state cancel microphone",()=>{const f=fixture();run(f,"voiceMicClick()");f.state.loading=true;run(f,"voiceControls(true)");assert.equal(f.instances[0].aborted,true);assert.equal(f.$("voice-mic").disabled,true);});
test("permission failure and timeout clearly reported",()=>{const f=fixture();run(f,"voiceMicClick()");f.instances[0].onerror({error:"not-allowed"});assert.match(f.$("voice-status").textContent,/permission denied/);run(f,"voiceMicClick()");[...f.timers.values()][0]();assert.equal(f.instances[1].aborted,true);assert.match(f.$("voice-status").textContent,/timed out/);});
test("overlong transcripts cannot truncate an order instruction",()=>{const f=fixture();f.c.long="x".repeat(4001);assert.equal(run(f,'voiceDraft("",long)'),null);assert.equal(run(f,'voiceDraft("hi"," ")'),null);});
test("local-only voice matching prefers exact language",()=>{const f=fixture();f.c.voices=[{lang:"hi-IN",localService:false},{lang:"en-US",localService:true},{lang:"en-IN",localService:true}];assert.equal(run(f,'pickLocalVoice(voices,"en-IN").lang'),"en-IN");assert.equal(run(f,'pickLocalVoice(voices,"hi-IN")'),null);});
test("playback requires a completed verified response and user gesture",()=>{const f=fixture();reply(f,"Paneer is available.");assert.equal(f.played.length,0);run(f,"speakReply(entry,turn)");assert.equal(f.played.length,1);assert.equal(f.played[0].text,"Paneer is available.");assert.equal(f.played[0].voice.localService,true);run(f,"speakReply(entry,turn)");assert.equal(f.cancelled,1);});
test("running or mismatched turns never speak",()=>{const f=fixture();reply(f,"unsafe partial","RUNNING");run(f,"speakReply(entry,turn)");assert.equal(f.played.length,0);reply(f);f.state.cid="different";run(f,"speakReply(entry,turn)");assert.equal(f.played.length,0);});
test("Hindi reply selects Hindi local voice; no remote fallback",()=>{const f=fixture();reply(f,"नमस्ते");run(f,"speakReply(entry,turn)");assert.equal(f.played[0].voice.lang,"hi-IN");const g=fixture({voices:[{lang:"hi-IN",localService:false}]});reply(g,"नमस्ते");run(g,"speakReply(entry,turn)");assert.equal(g.played.length,0);assert.match(g.$("voice-status").textContent,/No local Hindi/);});
test("long responses play chunks in order and stop on signout",()=>{const f=fixture();reply(f,"Paneer ".repeat(100));run(f,"speakReply(entry,turn)");const first=f.played[0];assert.ok(first.text.length<=180);first.onend();assert.equal(f.played.length,2);const second=f.played[1];run(f,"stopAllVoice(true)");second.onend();assert.equal(f.played.length,2);assert.equal(f.cancelled,1);});
test("manual voice block has no direct network or mutation calls",()=>{assert.doesNotMatch(block,/\.requestSubmit|\bfetch\s*\(|\bapi\s*\(|\bplace_order\b|\.submit\s*\(/);assert.match(src,/stopAllVoice\(true\)/);});

test("opt-in talk mode dispatches normal commands but not confirmations",()=>{
 const f=fixture();run(f,"startTalkMode()");let r=f.instances[0];r.onresult(result("find paneer under 300"));r.onend();
 assert.equal(f.sent,1);
 f.$("message-input").value="";run(f,"startVoiceRecognition()");r=f.instances[1];r.onresult(result("yes confirm"));r.onend();
 assert.equal(f.sent,1);assert.equal(f.$("message-input").value,"");assert.match(f.$("voice-status").textContent,/repeat clearly/i);
});
test("all recognized approval phrases stay manual, including Hindi",()=>{
 const f=fixture();
 for(const text of ["yes","confirm","approve","yes confirm","i confirm","yes please","yes, please","yes go ahead","yes, go ahead","please proceed","haan","han","ha","हाँ","हां","जी हाँ","ＹＥＳ!","password abc123"]){
   f.c.input=text;assert.equal(run(f,"voiceMayAutoSend(input)"),false,text);
 }
 for(const text of ["show my cart","cancel my order","summarize our conversation","1","पनीर दिखाओ"]){
   f.c.input=text;assert.equal(run(f,"voiceMayAutoSend(input)"),true,text);
 }
});
test("talk mode automatically speaks only completed current turns",()=>{
 const f=fixture();reply(f);run(f,"voiceState.talk=true;autoSpeakCompletedTurn(turn)");
 assert.equal(f.played.length,1);
 const g=fixture();reply(g,"Partial","RUNNING");run(g,"voiceState.talk=true;autoSpeakCompletedTurn(turn)");
 assert.equal(g.played.length,0);
});
test("online reply voice needs explicit opt-in; local voice still preferred",()=>{
 const remote={lang:"hi-IN",localService:false};
 const f=fixture({voices:[remote]});reply(f,"नमस्ते");
 run(f,"speakReply(entry,turn)");assert.equal(f.played.length,0);
 f.$("voice-online-replies").checked=true;f.$("voice-online-replies").change();
 run(f,"speakReply(entry,turn)");assert.equal(f.played.length,1);
 assert.equal(f.played[0].voice.localService,false);
 run(f,"stopAllVoice(true)");assert.equal(run(f,"voiceState.onlineReplies"),false);
});


test("Talk mode starts once, speaks the reply, and automatically resumes without a tap",()=>{
 const f=fixture();f.$("voice-talk-mode").checked=true;f.$("voice-talk-mode").change();
 assert.equal(f.instances.length,1);f.instances[0].onresult(result("Kadai Paneer for me"));f.instances[0].onend();assert.equal(f.sent,1);
 f.$("message-input").value="";reply(f,"Proposed cart change: Add one paneer. Reply yes to approve this exact change.");
 run(f,"autoSpeakCompletedTurn(turn)");assert.equal(f.instances.length,1);assert.equal(f.played.length,1);
 f.played[0].onend();assert.equal(run(f,"voiceState.replyHeard"),true);
 const resume=run(f,"voiceState.restart");f.timers.get(resume)();assert.equal(f.instances.length,2);
 f.instances[1].onresult(result("yes approved it"));f.instances[1].onend();assert.equal(f.sent,2);
 assert.equal(run(f,"voiceState.replyHeard"),false);
});
test("voice stop command is local and cancels restart; button also stops during playback",()=>{
 const f=fixture();run(f,"startTalkMode()");f.instances[0].onresult(result("talk mode off"));f.instances[0].onend();
 assert.equal(f.sent,0);assert.equal(run(f,"voiceState.talk"),false);assert.equal(f.$("voice-talk-mode").checked,false);
 run(f,"startTalkMode()");reply(f);run(f,"autoSpeakCompletedTurn(turn)");run(f,"voiceMicClick()");
 assert.equal(run(f,"voiceState.talk"),false);assert.equal(run(f,"voiceState.restart"),null);
});
test("mixed and unrecognized approvals are never sent automatically",()=>{
 const f=fixture();run(f,"startTalkMode();voiceState.replyHeard=true");
 for(const text of ["yes at distance to cart","yes but change dish","yes if cheaper","i approve if cheaper","yes?","password test"]){
  f.c.input=text;assert.equal(run(f,"voiceMaySendLive(input)"),false,text);
 }
 f.c.input="yes approve it";assert.equal(run(f,"voiceMaySendLive(input)"),true);
});
test("idle speech retry and late callback after stop are safe",()=>{
 const f=fixture();run(f,"startTalkMode()");f.instances[0].onerror({error:"no-speech"});
 const timer=run(f,"voiceState.restart");assert.ok(timer);const stale=f.timers.get(timer);
 run(f,"endTalkMode()");stale();assert.equal(f.instances.length,1);assert.equal(f.sent,0);
});

test("spoken reaffirmation requires the previous reply to have been heard",()=>{
 const f=fixture();run(f,"startTalkMode()");
 for(const text of ["I said yes","I just said yes","I said, yes"]){
  f.c.input=text;assert.equal(run(f,"voiceMaySendLive(input)"),false,text);
  run(f,"voiceState.replyHeard=true");assert.equal(run(f,"voiceMaySendLive(input)"),true,text);
  run(f,"voiceState.replyHeard=false");
 }
 run(f,"voiceState.replyHeard=true");f.c.input="I said yes if cheaper";
 assert.equal(run(f,"voiceMaySendLive(input)"),false);
});

test("natural spoken cart-add confirmation needs the preceding reply",()=>{
 const f=fixture();run(f,"startTalkMode()");
 for(const text of ["Yes, please add it","yes please add this item to my cart","I said yes, add that item please"]){
  f.c.input=text;
  run(f,"voiceState.replyHeard=false");
  assert.equal(run(f,"voiceMaySendLive(input)"),false,text);
  run(f,"voiceState.replyHeard=true");
  assert.equal(run(f,"voiceMaySendLive(input)"),true,text);
 }
 for(const text of ["yes please add it if cheaper","yes please add it and place the order","yes please add two","yes please add it?"]){
  f.c.input=text;assert.equal(run(f,"voiceMaySendLive(input)"),false,text);
 }
});
