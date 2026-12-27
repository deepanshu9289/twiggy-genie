import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
const js=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const block=js.split("// TWIGGY VERIFIED REGISTRATION START")[1].split("// TWIGGY VERIFIED REGISTRATION END")[0];
const ctx=vm.createContext({});
vm.runInContext(block,ctx);
test("registration accepts only a verified pending response contract",()=>{
  assert.equal(vm.runInContext('validRegistrationChallenge({status:"verification_required",challenge_id:"a".repeat(43),expires_in:600})',ctx),true);
  assert.equal(vm.runInContext('validRegistrationChallenge({status:"success",challenge_id:"a".repeat(43),expires_in:600})',ctx),false);
  assert.equal(vm.runInContext('validRegistrationChallenge({status:"verification_required",challenge_id:"a".repeat(43),expires_in:0})',ctx),false);
});
test("OTP requires six digits and retains leading zeros",()=>{
  assert.equal(vm.runInContext('validRegistrationCode("012345")',ctx),true);
  for(const value of ["12345","1234567","12a456"," 12345"])assert.equal(vm.runInContext("validRegistrationCode("+JSON.stringify(value)+")",ctx),false);
});
test("register and verify branches return before login",()=>{
  const submit=js.split('$("auth-form").addEventListener("submit"')[1].split('$("logout").addEventListener')[0];
  assert.match(submit,/api\("\/auth\/register"/);
  assert.match(submit,/setMode\("verify"\)[\s\S]*?return;[\s\S]*?api\("\/auth\/register\/verify"/);
  assert.match(submit,/setMode\("login"\)[\s\S]*?return;[\s\S]*?api\("\/ui\/session\/login"/);
});
