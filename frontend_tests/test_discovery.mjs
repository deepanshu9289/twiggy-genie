import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
const src=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const block=src.split("// TWIGGY DISCOVERY START")[1].split("// TWIGGY DISCOVERY END")[0];
const base={query:"paneer",city:"Delhi",budget:"250",diet:"veg",jain:true,allergens:"peanut, dairy",dislikes:"mushroom",spice:"2",rating:"4"};
const dish={dish_id:"D1",dish_name:"Paneer",restaurant:"Catalog restaurant",price:200,rating:4.5,restaurant_rating:4.2,prep_minutes:20,diet:"veg",recommendation_score:80,safety_checks:{allergens:{allowed:true},jain:{allowed:true},spice:{allowed:true}}};
const response={status:"success",recommendations:[dish],required_fields:[],total_recommendations:1,total_eligible:1,order_placed:false,external_platform_data_available:false,price_scope:"dish_price_only",preferences:{city:"Delhi",budget:250}};
function fixture(options={}){
  const elements=new Map(),calls=[];
  const profile={user_id:"u1",diet:"veg",preferred_budget:options.saved??250,jain_only:true,allergens:["peanut"],max_spice:2,min_rating:4};
  function node(tag,cls="",text=""){
    return {tag,cls,textContent:text,children:[],disabled:false,value:"",checked:false,hidden:false,
      append(...children){this.children.push(...children)},replaceChildren(...children){this.children=children},
      setAttribute(){},requestSubmit(){return this.submit({preventDefault(){}});},addEventListener(ev,cb){this[ev]=cb;}};
  }
  const $=id=>{if(!elements.has(id))elements.set(id,node("div"));return elements.get(id)};
  const state={token:"fixture-only",customerId:"u1",generation:0,loading:false,busy:false,pending:null};
  const context=vm.createContext({base,dish,response,state,$,node,UIError:Error,
    objectResponse:d=>{if(!d||typeof d!=="object"||Array.isArray(d))throw new Error("invalid");return d;},
    currentPanel:"discover",canUse:e=>e===state.generation&&!!state.token,
    lockControls(){},selectNavigation(){},closeMenu(){},notice(){},
    show:(id,on)=>{$(id).hidden=!on},setText:(id,t)=>{$(id).textContent=t},
    heading:(a,b)=>node("header","",a+" "+b),card:(a,b,c)=>node("article","",[a,b,c].join(" ")),
    errorCard:t=>node("article","",t),panelButton:(t,cb)=>{const b=node("button","",t);b.click=cb;return b;},
    window:{confirm:()=>options.confirm!==false},ui20Owner:v=>{if(v.user_id!==state.customerId)throw new Error("wrong owner");return v;},
    displayValue:x=>String(x??""),rupees:x=>"INR "+x,infoRows:x=>node("dl","",JSON.stringify(x)),
    safeError:e=>e.message,api:async(path,opts)=>{calls.push({path,opts});
      if(path==="/profile/context")return {profile:{...profile},effective_city:"Delhi",has_default_address:true};
      if(path==="/profile"&&opts.method==="PATCH"){if(options.patchError)throw new Error("network unavailable");Object.assign(profile,opts.body);return {...profile};}
      return options.response??response;}
  });
  vm.runInContext(block,context);return {context,$,calls,state};
}
const run=(code,f=fixture())=>vm.runInContext(code,f.context);
const json=v=>JSON.parse(JSON.stringify(v));
const descendants=el=>[el,...el.children.flatMap(descendants)];
test("payload uses exact allowed fields, numeric types and trimmed lists",()=>{
  const body=json(run("buildDiscoveryRequest(base)"));
  assert.deepEqual(body,{query:"paneer",limit:50,city:"Delhi",budget:250,diet:"veg",jain_only:true,allergens:["peanut","dairy"],disliked_ingredients:["mushroom"],max_spice:2,min_rating:4});
});
test("blank optional values do not override saved profile",()=>{
  const body=run('buildDiscoveryRequest({...base,city:"",budget:"",diet:"",jain:false})');
  for(const key of ["city","budget","diet","jain_only"])assert.equal(Object.hasOwn(body,key),false);
});
test("bad numeric and query values rejected",()=>{
  for(const value of ['{budget:"0"}','{budget:"Infinity"}','{spice:"2.5"}','{rating:"6"}','{rating:""}','{query:"x".repeat(201)}'])assert.throws(()=>run("buildDiscoveryRequest({...base,..."+value+"})"));
});
test("valid response and zero matches accepted",()=>{
  assert.equal(run("validateDiscoveryResult(response).recommendations.length"),1);
  assert.equal(run('validateDiscoveryResult({...response,status:"no_matches",recommendations:[],total_recommendations:0,total_eligible:0}).status'),"no_matches");
});
test("unsafe or inconsistent responses cannot render",()=>{
  for(const code of [
    "({...response,order_placed:true})","({...response,external_platform_data_available:true})",
    "({...response,total_recommendations:0})","({...response,price_scope:'other'})",
    "({...response,recommendations:[{...dish,price:-1}]})",
    "({...response,recommendations:[{...dish,safety_checks:{allergens:{allowed:false}}}]})"
  ])assert.throws(()=>run("validateDiscoveryResult("+code+")"));
});
test("sort is scoped to returned list and does not mutate it",()=>{
  assert.deepEqual(json(run('(()=>{const items=[dish,{...dish,dish_id:"D2",price:100,rating:3,prep_minutes:10,recommendation_score:65}];return [rankDiscovery(items,"price").map(d=>d.dish_id),rankDiscovery(items,"rating").map(d=>d.dish_id),rankDiscovery(items,"fastest").map(d=>d.dish_id),items.map(d=>d.dish_id)]})()')),[["D2","D1"],["D1","D2"],["D2","D1"],["D1","D2"]]);
});
test("actual form sends authenticated personalization request, not raw search",async()=>{
  const f=fixture();await run("openDiscoveryPanel()",f);
  const form=descendants(f.$("commerce-panel")).find(e=>e.tag==="form");
  const diet=descendants(form).find(e=>e.tag==="select"&&e.value==="veg");
  assert.equal(diet.disabled,true);
  await form.submit({preventDefault(){}});
  assert.equal(f.calls.length,2);assert.equal(f.calls[1].path,"/profile/recommendations");assert.equal(f.calls[1].opts.method,"POST");
  assert.equal(Object.hasOwn(f.calls[1].opts.body,"city"),false);assert.equal(Object.hasOwn(f.calls[1].opts.body,"diet"),false);
  assert.equal(f.calls[1].opts.body.jain_only,true);assert.equal(f.state.loading,false);
  assert.ok(descendants(f.$("commerce-panel")).some(e=>e.textContent==="Paneer"));
});
test("pending action prevents form submission",async()=>{
  const f=fixture();await run("openDiscoveryPanel()",f);
  f.state.pending={};const form=descendants(f.$("commerce-panel")).find(e=>e.tag==="form");
  await form.submit({preventDefault(){}});assert.equal(f.calls.length,1);
});
test("stale session cannot render results",async()=>{
  const f=fixture();await run("openDiscoveryPanel()",f);
  const form=descendants(f.$("commerce-panel")).find(e=>e.tag==="form");
  const pending=form.submit({preventDefault(){}});f.state.token=null;f.state.generation++;
  f.$("commerce-panel").replaceChildren();await pending;
  assert.equal(f.$("commerce-panel").children.length,0);
});
test("effective budget is the stricter cap; invalid precision not accepted",()=>{
  assert.deepEqual(json(run('discoveryBudgetInfo(0.01,"300")')),{saved:0.01,requested:300,effective:0.01,capped:true});
  assert.equal(run('discoveryBudgetInfo(500,"300").effective'),300);
  assert.equal(run('discoveryBudgetInfo(null,"300").effective'),300);
  assert.equal(run('discoveryBudgetInfo(300,"").effective'),300);
  assert.equal(run('discoveryBudgetInfo(0.01,"300.001").capped'),false);
  assert.equal(run('discoveryBudgetInfo(0.01,"1000001").capped'),false);
  assert.throws(()=>run('buildDiscoveryRequest({...base,budget:"300.001"})'));
});
test("saved 0.01 cap is visible and explicit PATCH updates budget only",async()=>{
  const f=fixture({saved:0.01});await run("openDiscoveryPanel()",f);
  const form=descendants(f.$("commerce-panel")).find(e=>e.tag==="form");
  const budget=descendants(form).find(e=>e.placeholder==="Use saved budget if available");
  const action=descendants(form).find(e=>e.cls==="small-button");
  budget.value="300";budget.input();
  assert.equal(action.hidden,false);
  assert.match(action.textContent,/300/);
  assert.ok(descendants(form).some(e=>e.textContent.includes("Effective maximum: INR 0.01")));
  assert.equal(f.calls.length,1);
  await action.click();
  assert.equal(f.calls.length,2);
  assert.equal(f.calls[1].path,"/profile");
  assert.deepEqual(json(f.calls[1].opts),{method:"PATCH",body:{preferred_budget:300}});
  assert.equal(action.hidden,true);
  assert.ok(descendants(form).some(e=>e.textContent.includes("Effective maximum: INR 300")));
  await form.submit({preventDefault(){}});
  assert.equal(f.calls[2].opts.body.budget,300);
  assert.equal(f.calls[2].opts.body.jain_only,true);
});
test("cancelled confirmation sends no PATCH; uncertain update displays no success",async()=>{
  for(const options of [{saved:0.01,confirm:false},{saved:0.01,patchError:true}]){
    const f=fixture(options);await run("openDiscoveryPanel()",f);
    const form=descendants(f.$("commerce-panel")).find(e=>e.tag==="form");
    const budget=descendants(form).find(e=>e.placeholder==="Use saved budget if available");
    budget.value="300";budget.input();
    await descendants(form).find(e=>e.cls==="small-button").click();
    assert.equal(f.calls.length,options.patchError?2:1);
    assert.ok(descendants(form).some(e=>e.textContent.includes("Effective maximum: INR 0.01")));
    assert.ok(!descendants(form).some(e=>e.textContent.includes("Saved budget updated.")));
  }
});
test("empty results explain effective filters and offer alternatives with restrictions intact",async()=>{
  const empty={...response,status:"no_matches",recommendations:[],total_recommendations:0,total_eligible:0,
    excluded_reasons:{disliked_ingredient_name_match:2},preferences:{city:"Delhi",query:"paneer",budget:0.01,diet:"veg",jain_only:true,allergens:["peanut"]}};
  const f=fixture({saved:0.01,response:empty});await run("openDiscoveryPanel()",f);
  const form=descendants(f.$("commerce-panel")).find(e=>e.tag==="form");
  descendants(form).find(e=>e.type==="search").value="paneer";
  await form.submit({preventDefault(){}});
  const panel=descendants(f.$("commerce-panel"));
  assert.ok(panel.some(e=>e.textContent.includes("Effective budget")&&e.textContent.includes("0.01")&&e.textContent.includes("Disliked ingredient name match")));
  await panel.find(e=>e.textContent==="Show other dishes within these filters").click();
  assert.equal(f.calls.length,3);
  const first=json(f.calls[1].opts.body),second=json(f.calls[2].opts.body);
  assert.deepEqual(second,{...first,query:""});
});
