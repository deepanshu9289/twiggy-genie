import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
const src=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const block=src.split("// TWIGGY COMPLETE STEP 20 START")[1].split("// TWIGGY COMPLETE STEP 20 END")[0];
function context(){
 const c=vm.createContext({UIError:Error,state:{token:"fixture",customerId:"u1"},liveCart:{writing:false},cartInteger:(n,min=0,max=Number.MAX_SAFE_INTEGER)=>Number.isSafeInteger(n)&&n>=min&&n<=max});
 vm.runInContext(block,c);return c;
}
function call(fn,args){const c=context();c.args=args;return vm.runInContext(fn+"(...args)",c);}
const initial={order_mode:"simulation",currency:"INR",pricing_scope:"dish_subtotal",order_placed:false,confirmation_id:"fixture-c",confirmation_stage:"initial",expires_at:9999999999,total_price:300,items:[{dish_id:"D1",dish_name:"Paneer",quantity:2,line_total:300}],eta_minutes:20,status:"AWAITING_CONFIRMATION",requires_additional_confirmation:false,user_id:"u1",delivery_address:{address_line1:"Fixture"}};
test("add request uses revision and explicit quantity",()=>{const r=call("ui20AddRequest",["D1",3]);assert.equal(r.path,"/cart/items?expected_revision=3");assert.equal(r.options.method,"POST");assert.equal(r.options.body.quantity,1);});
test("reject malformed add target",()=>assert.throws(()=>call("ui20AddRequest",["",1])));
test("reject stale-invalid revision",()=>assert.throws(()=>call("ui20AddRequest",["D1",-1])));
test("initial valid server preview",()=>assert.equal(call("ui20PreviewValid",[initial,"initial"]).total_price,300));
test("reject other customer preview",()=>assert.throws(()=>call("ui20PreviewValid",[{...initial,user_id:"u2"},"initial"])));
test("reject forged price",()=>assert.throws(()=>call("ui20PreviewValid",[{...initial,total_price:301},"initial"])));
test("reject payment or external order mode",()=>assert.throws(()=>call("ui20PreviewValid",[{...initial,order_mode:"real"},"initial"])));
test("high value requires second consent",()=>{const h={...initial,total_price:2001,items:[{...initial.items[0],line_total:2001}],requires_additional_confirmation:true};assert.equal(call("ui20PreviewValid",[h,"initial"]).requires_additional_confirmation,true);assert.throws(()=>call("ui20PreviewValid",[{...h,requires_additional_confirmation:false},"initial"]));});
test("high value response must use second stage",()=>{const h={...initial,total_price:2500,items:[{...initial.items[0],line_total:2500}],requires_additional_confirmation:true,status:"AWAITING_ADDITIONAL_CONFIRMATION",confirmation_stage:"high_value_confirmation"};assert.equal(call("ui20PreviewValid",[h,"high"]).total_price,2500);assert.throws(()=>call("ui20PreviewValid",[h,"initial"]));});
test("empty coordinates rejected, true zero allowed",()=>{assert.throws(()=>call("ui20Number",["",-90,90]));assert.equal(call("ui20Number",["0",-90,90]),0);});
test("out-of-range coordinates rejected",()=>assert.throws(()=>call("ui20Number",["181",-180,180])));
test("empty budget becomes null",()=>assert.equal(call("ui20Number",["",0.01,10000,true]),null));
test("unchanged profile fields not overwritten",()=>{const result=call("ui20Changed",[{diet:"veg",max_spice:2},{diet:"veg",max_spice:3}]);assert.equal(result.max_spice,3);assert.deepEqual(Object.keys(result),["max_spice"]);});
test("AI and unresolved mutations lock direct controls",()=>{const c=context();c.state.pending={};assert.equal(vm.runInContext("ui20Idle()",c),false);});
test("new UI features are wired",()=>{for(const needle of ["el.append(ui20AddControl(dish))","el.append(ui20AddControl(d))","ui20CheckoutControl(data)","ui20Open(section)","ui20StopTracking()"])assert.ok(src.includes(needle),needle);});
