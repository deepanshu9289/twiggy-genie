import test from "node:test";
import assert from "node:assert/strict";
import vm from "node:vm";
import {readFileSync} from "node:fs";
const source=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const code=source.split("// TWIGGY LIVE CART START")[1].split("// TWIGGY LIVE CART END")[0];
function fixture(){
  const el=()=>({addEventListener(){},setAttribute(){},classList:{toggle(){},remove(){}},replaceChildren(){}});
  const context=vm.createContext({UIError:Error,$:el,window:{addEventListener(){},setInterval(){}},document:{addEventListener(){},querySelectorAll:()=>[]},state:{token:"fixture",generation:0}});
  vm.runInContext(code,context);
  return context;
}
const valid={user_id:"customer-a",revision:2,items:[{dish_id:"D1",quantity:2,unit_price:100,line_total:200,is_valid:true,issues:[]}],
  issues:[],total_items:1,total_quantity:2,subtotal:200,currency:"INR",pricing_scope:"listed",is_empty:false,is_valid:true,requires_additional_confirmation:false,preferred_budget:300};
function validate(c,value,user="customer-a"){
  c.value=value;c.user=user;return vm.runInContext("validateLiveCart(value,user)",c);
}
test("valid authenticated server snapshot",()=>assert.equal(validate(fixture(),valid).revision,2));
test("rejects other customer",()=>assert.throws(()=>validate(fixture(),valid,"customer-b")));
test("rejects inconsistent totals",()=>assert.throws(()=>validate(fixture(),{...valid,total_quantity:3})));
test("rejects duplicate dish ids",()=>assert.throws(()=>validate(fixture(),{...valid,items:[valid.items[0],valid.items[0]],total_items:2,total_quantity:4})));
test("rejects invalid quantity",()=>assert.throws(()=>validate(fixture(),{...valid,items:[{...valid.items[0],quantity:100}]})));
test("rejects invalid revision",()=>assert.throws(()=>validate(fixture(),{...valid,revision:-1})));
test("rejects missing safety status",()=>assert.throws(()=>validate(fixture(),{...valid,is_valid:null})));
test("allows missing catalog price safely",()=>assert.equal(validate(fixture(),{...valid,subtotal:null,items:[{...valid.items[0],unit_price:null,line_total:null}]}).subtotal,null));
test("quantity change uses exact revision and encoded ID",()=>{
 const c=fixture();const r=vm.runInContext('liveCartRequest({dish_id:"D/1"},3,7)',c);
 assert.equal(r.path,"/cart/items/D%2F1?expected_revision=7");assert.equal(r.options.method,"PATCH");assert.equal(r.options.body.quantity,3);
});
test("removal guarded by revision",()=>{
 const r=vm.runInContext('liveCartRequest({dish_id:"D1"},null,3)',fixture());
 assert.equal(r.options.method,"DELETE");assert.equal(r.path,"/cart/items/D1?expected_revision=3");
});
test("bad request rejected",()=>assert.throws(()=>vm.runInContext('liveCartRequest({dish_id:"D1"},0,1)',fixture())));
test("writes locked while AI operation unresolved",()=>{
 const c=fixture();c.state.pending={};assert.equal(vm.runInContext("liveCartLocked()",c),true);
});
test("cart code cannot place orders or send approval automatically",()=>{
 assert.doesNotMatch(code,/\/orders\/place|requestSubmit\(/);
 assert.match(code,/Do not place an order/);
});
