import test from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import vm from "node:vm";
const src=fs.readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const code=src.slice(src.indexOf("function ui20CheckoutAddressHelp("),src.indexOf("function ui20CheckoutDialog("));
const ready={user_id:"u1",has_default_address:true,eta_available:true};
function fixture(context=ready,{stale=false,reject=false,invalid=false}={}){
 const calls=[],notices=[],opens=[],dialogs=[];
 const state={generation:1,customerId:"u1",loading:false};
 const scope={state,liveCart:{data:{is_empty:false,is_valid:!invalid}},
  UIError:Error,ui20Idle:()=>!state.loading,lockControls:()=>{},
  canUse:epoch=>epoch===state.generation,
  api:async(path,opts)=>{
   calls.push([path,opts?.method??"GET"]);
   if(path==="/profile/context"){if(stale){state.generation++;state.loading=false;}return context;}
   if(path==="/orders/preview"){if(reject)throw new Error("Conflict");return {delivery_address:{id:"a"}};}
   throw new Error("Unexpected call");
  },
  ui20PreviewValid:v=>v,ui20CheckoutDialog:(...args)=>dialogs.push(args),
  ui20Open:async(...args)=>{assert.equal(state.loading,false);opens.push(args);},
  notice:x=>notices.push(x),safeError:e=>e.message};
 vm.createContext(scope);vm.runInContext(code,scope);
 return {calls,notices,opens,dialogs,state,run:()=>vm.runInContext("ui20StartCheckout()",scope)};
}
test("missing address opens address management without creating preview",async()=>{
 const f=fixture({...ready,has_default_address:false,eta_available:false});await f.run();
 assert.deepEqual(f.calls,[["/profile/context","GET"]]);assert.equal(f.opens[0][0],"addresses");
 assert.match(f.opens[0][1],/Add a default delivery address/);assert.equal(f.dialogs.length,0);
});
test("unsupported delivery address explains recovery",async()=>{
 const f=fixture({...ready,eta_available:false});await f.run();
 assert.equal(f.calls.length,1);assert.match(f.opens[0][1],/incomplete or unsupported/);
});
test("ready address opens verified preview only, never places an order",async()=>{
 const f=fixture();await f.run();
 assert.deepEqual(f.calls,[["/profile/context","GET"],["/orders/preview","POST"]]);
 assert.equal(f.dialogs.length,1);assert.equal(f.opens.length,0);assert.equal(f.state.loading,false);
});
test("malformed or foreign context fails closed",async()=>{
 for(const c of [null,{...ready,user_id:"other"},{...ready,has_default_address:false},{...ready,eta_available:null}]){
  const f=fixture(c);await f.run();assert.equal(f.calls.length,1);
  assert.match(f.notices[0],/Delivery readiness could not be verified/);assert.equal(f.opens.length,0);
 }
});
test("stale session does not navigate or request preview",async()=>{
 const f=fixture(ready,{stale:true});await f.run();assert.equal(f.calls.length,1);assert.equal(f.opens.length,0);assert.equal(f.dialogs.length,0);
});
test("invalid cart makes no requests",async()=>{
 const f=fixture(ready,{invalid:true});await f.run();assert.equal(f.calls.length,0);
});
test("server preview rejection remains visible and does not place order",async()=>{
 const f=fixture(ready,{reject:true});await f.run();assert.match(f.notices[0],/Conflict/);assert.equal(f.dialogs.length,0);assert.equal(f.state.loading,false);
});
