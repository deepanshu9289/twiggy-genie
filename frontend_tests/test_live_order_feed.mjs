import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
const src=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const block=src.split("// TWIGGY LIVE ORDER FEED START")[1].split("// TWIGGY LIVE ORDER FEED END")[0];
const id="11111111-1111-4111-8111-111111111111";
const entry=status=>({status,created_at:"2026-12-26 09:00:00"});
const snap=(status="ACCEPTED",history=["PLACED","ACCEPTED"],owner="u")=>({user_id:owner,order_mode:"simulation",active_count:["DELIVERED","CANCELLED"].includes(status)?0:1,orders:[{order_id:id,status,history:history.map(entry)}]});
function fixture(){
 const panels=new Map();
 function node(tag,cls="",text=""){return {tag,cls,textContent:text,children:[],hidden:false,scrollTop:0,scrollHeight:0,clientHeight:0,append(...a){this.children.push(...a)},replaceChildren(...a){this.children=a},setAttribute(){},addEventListener(k,fn){this[k]=fn}};}
 const $=id=>{if(!panels.has(id))panels.set(id,node("div"));return panels.get(id)};
 const c=vm.createContext({UIError:Error,validId:v=>v===id,node,$,scrollThread(){},clearTimeout(){},state:{token:"fixture",customerId:"u",generation:0},currentPanel:"dashboard"});
 vm.runInContext(block,c);return {c,$};
}
function validate(p){const {c}=fixture();c.p=p;return vm.runInContext('validateOrderFeed(p,"u")',c);}
test("accept real lifecycle and cancellation",()=>{assert.equal(validate(snap()).orders[0].status,"ACCEPTED");assert.equal(validate(snap("CANCELLED",["PLACED","CANCELLED"])).orders[0].status,"CANCELLED");});
test("reject other customer's feed",()=>assert.throws(()=>validate(snap("ACCEPTED",["PLACED","ACCEPTED"],"other"))));
test("reject forged transitions and unknown state",()=>{assert.throws(()=>validate(snap("DELIVERED",["PLACED","DELIVERED"])));assert.throws(()=>validate(snap("CANCELLED",["PLACED","ACCEPTED","PREPARING","CANCELLED"])));assert.throws(()=>validate(snap("FUNDS_CHARGED",["PLACED"])));});
test("reject duplicate order ids and non-simulation",()=>{const p=snap();p.orders.push(p.orders[0]);assert.throws(()=>validate(p));assert.throws(()=>validate({...snap(),order_mode:"real"}));});
test("renders verified state and clears on signout/navigation",()=>{const {c,$}=fixture();c.p=snap();vm.runInContext("renderOrderFeed(p,true)",c);assert.equal($("live-order-updates").hidden,false);assert.match(JSON.stringify($("live-order-updates")),/Restaurant accepted/);vm.runInContext('renderOrderFeed(p,false)',c);assert.match(JSON.stringify($("live-order-updates")),/Last verified status/);vm.runInContext('stopOrderFeed()',c);assert.equal($("live-order-updates").children.length,0);assert.equal($("live-order-updates").hidden,true);});
test("empty connected feed is hidden",()=>{const {c,$}=fixture();c.p={user_id:"u",order_mode:"simulation",active_count:0,orders:[]};vm.runInContext("renderOrderFeed(p,true)",c);assert.equal($("live-order-updates").hidden,true);});
test("feed is connected to navigation and signed-in session",()=>{assert.match(src,/orderFeedNavigation\(section\)/);assert.match(src,/state\.controller\?\.abort\(\); stopOrderFeed\(\)/);assert.match(block,/Authorization:"Bearer "\+state.token/);assert.match(block,/feed\.customer/);});
test("transport receives pushed snapshots and logout blocks late data",async()=>{
 const {c,$}=fixture();
 const requests=[];let receive;let finish;const gate=new Promise(resolve=>{finish=resolve});
 Object.assign(c,{AbortController,canUse:epoch=>epoch===c.state.generation&&!!c.state.token,
   setTimeout:()=>1,clearTimeout(){},
   fetch:async(path,options)=>{requests.push({path,options});return {ok:true,status:200}},
   readSSE:async(response,handler)=>{receive=handler;await gate}});
 vm.runInContext('orderFeedNavigation("dashboard")',c);
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(requests.length,1);
 assert.equal(requests[0].path,"/orders/live/stream");
 assert.equal(requests[0].options.headers.Authorization,"Bearer fixture");
 receive({event:"orders",payload:snap()});
 assert.match(JSON.stringify($("live-order-updates")),/Restaurant accepted/);
 receive({event:"orders",payload:snap("DELIVERED",["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"])});
 assert.equal($("live-order-updates").hidden,true);
 assert.match(JSON.stringify($("order-completed-banner")),/Order delivered/);
 vm.runInContext('stopOrderFeed()',c);
 assert.equal(requests[0].options.signal.aborted,true);
 receive({event:"orders",payload:snap()});
 assert.equal($("live-order-updates").children.length,0);
 finish();
 await new Promise(resolve=>setImmediate(resolve));
 assert.equal(requests.length,1);
});

test("chat never contains live tracking and historical terminal orders never pin",()=>{
 const {c,$}=fixture();c.p=snap();vm.runInContext('currentPanel="chat";renderOrderFeed(p,true)',c);
 assert.equal($("live-order-updates").hidden,true);
 c.p=snap("DELIVERED",["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]);
 vm.runInContext("updateOrderNotices(p);renderCompletedOrders()",c);
 assert.equal($("order-completed-banner").hidden,true);
});
test("delivered transition creates one dismissible banner; reconnect does not resurrect it",()=>{
 const {c,$}=fixture();c.p=snap();vm.runInContext("updateOrderNotices(p);renderCompletedOrders();renderOrderFeed(p,true)",c);
 assert.equal($("live-order-updates").hidden,false);
 c.p=snap("DELIVERED",["PLACED","ACCEPTED","PREPARING","OUT_FOR_DELIVERY","DELIVERED"]);
 vm.runInContext("updateOrderNotices(p);renderCompletedOrders();renderOrderFeed(p,true)",c);
 assert.equal($("live-order-updates").hidden,true);
 assert.equal($("order-completed-banner").hidden,false);
 $("order-completed-banner").children[0].children[1].click();
 assert.equal($("order-completed-banner").hidden,true);
 vm.runInContext("updateOrderNotices(p);renderCompletedOrders()",c);
 assert.equal($("order-completed-banner").hidden,true);
});
