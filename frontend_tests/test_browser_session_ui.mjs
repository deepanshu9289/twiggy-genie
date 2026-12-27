import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {readFileSync} from "node:fs";
const source=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const helper=source.split("// TWIGGY BROWSER SESSION START")[1].split("// TWIGGY BROWSER SESSION END")[0];
function fixture(fetch){
  const calls=[],els=new Map(),state={generation:0};
  const c=vm.createContext({fetch,state,UIError:Error,
    $:id=>{if(!els.has(id))els.set(id,{});return els.get(id);},
    setText:(id,v)=>calls.push(["text",id,v]),show:(id,v)=>calls.push(["show",id,v]),
    safeError:error=>error.message,signOut:(...a)=>calls.push(["signOut",...a]),
    finishBrowserSignIn:async(token,epoch)=>calls.push(["finish",token,epoch])});
  vm.runInContext(helper,c);return {c,calls,els,state};
}
test("refresh restores existing session through a same-origin POST",async()=>{
  const requests=[];
  const f=fixture(async(path,options)=>{requests.push([path,options]);return {ok:true,status:200,json:async()=>({access_token:"fixture"})};});
  await vm.runInContext("restoreBrowserSession()",f.c);
  assert.equal(requests[0][0],"/ui/session/restore");
  assert.equal(requests[0][1].headers["X-Twiggy-Browser"],"1");
  assert.equal(requests[0][1].credentials,"same-origin");
  assert.equal(f.calls[0][0],"finish");
  assert.equal(f.els.get("auth-submit").disabled,false);
});
test("missing or expired cookie remains signed out without a misleading error",async()=>{
  const f=fixture(async()=>({ok:false,status:401}));
  await vm.runInContext("restoreBrowserSession()",f.c);
  assert.equal(f.calls.length,0);
});
test("a late restore cannot sign in a replaced session",async()=>{
  let resolve;
  const f=fixture(()=>new Promise(r=>resolve=r));
  const pending=vm.runInContext("restoreBrowserSession()",f.c);
  f.state.generation++;
  resolve({ok:true,status:200,json:async()=>({access_token:"fixture"})});
  await pending;
  assert.equal(f.calls.length,0);
});
test("logout failure is visible rather than claiming successful revocation",async()=>{
  const f=fixture(async()=>({ok:false,status:503}));
  assert.equal(await vm.runInContext("revokeBrowserLogin()",f.c),false);
  assert.match(f.calls[0][2],/could not be confirmed/);
});
