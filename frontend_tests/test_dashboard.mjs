import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";

const source=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const block=source.split("// TWIGGY DASHBOARD START")[1].split("// TWIGGY DASHBOARD END")[0];
function fixture(responses={}){
  const calls=[];const ids=new Map();
  function element(tag="",cls="",text=""){
    return {tag,cls,textContent:text,children:[],hidden:false,dataset:{},classList:{add(){}},attrs:{},
      append(...items){this.children.push(...items)},replaceChildren(...items){this.children=items},
      setAttribute(k,v){this.attrs[k]=v},removeAttribute(k){delete this.attrs[k]},
      addEventListener(k,fn){this[k]=fn},focus(){}};
  }
  const $=id=>{if(!ids.has(id))ids.set(id,element());return ids.get(id)};
  $("account-name").textContent="Demo Customer";
  const state={token:"synthetic-test-token",generation:0,loading:false,busy:false,pending:null,cid:null,conversations:[]};
  const context=vm.createContext({state,$,node:element,document:{querySelectorAll:()=>[]},UIError:Error,
    show:(id,on)=>{$(id).hidden=!on},setText:(id,v)=>{$(id).textContent=v},
    closeMenu(){},notice(){},lockControls(){},canUse:e=>e===state.generation&&!!state.token,safeError:e=>e.message,
    api:async path=>{calls.push(path);const value=responses[path];if(value instanceof Error)throw value;return value;}});
  vm.runInContext(block,context);
  return {context,$,state,calls};
}
const flatten=el=>[el.textContent,...el.children.flatMap(flatten)].join(" ");
test("dashboard distinguishes zero from unknown",()=>{
  const {context}=fixture();
  const rows=JSON.parse(vm.runInContext('JSON.stringify(dashboardMetrics(null,{total_quantity:0,is_empty:true},null))',context));
  assert.deepEqual(rows.map(r=>r[1]),["Unavailable","Unavailable","0","Unavailable"]);
});
test("dashboard loads real endpoint shapes independently",async()=>{
  const f=fixture({"/profile/context":{profile:{preferred_budget:300},effective_city:"Delhi",requires_address:true},
    "/cart":new Error("unavailable"),"/orders?limit=1&offset=0":{total_orders:0}});
  await vm.runInContext('openPanel("dashboard")',f.context);
  const output=flatten(f.$("commerce-panel"));
  assert.match(output,/Delhi/);assert.match(output,/300/);assert.match(output,/Unavailable/);assert.match(output,/Orders 0/);
  assert.equal(f.calls.length,3);assert.equal(f.state.loading,false);assert.equal(f.$("thread").hidden,true);
});
test("navigation does not run during pending action",async()=>{
  const f=fixture();f.state.pending={};
  await vm.runInContext('openPanel("cart")',f.context);
  assert.equal(f.calls.length,0);
});
test("address response validation accepts supported wrappers",()=>{
  const {context}=fixture();
  assert.equal(vm.runInContext('addressRows({addresses:[{}]}).length',context),1);
  assert.throws(()=>vm.runInContext('addressRows({error:"bad"})',context));
});
test("chat shortcut prepares draft without sending or touching backend",()=>{
  const f=fixture();
  vm.runInContext('draftPrompt("Check menu")',f.context);
  assert.equal(f.$("message-input").value,"Check menu");assert.equal(f.calls.length,0);
  assert.equal(f.$("thread").hidden,false);assert.equal(f.$("commerce-panel").hidden,true);
});
test("late response does not display private data after logout",async()=>{
  const f=fixture({"/cart":{items:[],total_quantity:0,subtotal:0,is_valid:true}});
  const result=vm.runInContext('openPanel("cart")',f.context);
  f.state.token=null;f.state.generation++;
  f.$("commerce-panel").replaceChildren();
  await result;
  assert.equal(f.$("commerce-panel").children.length,0);
});
