import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
const source=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const block=source.split("// TWIGGY ACCOUNT SETTINGS START")[1].split("// TWIGGY ACCOUNT SETTINGS END")[0];
const ctx=vm.createContext({});vm.runInContext(block,ctx);
test("confirmation requires exact DELETE and current password",()=>{
  assert.equal(vm.runInContext('validDeletionConfirmation("old123","DELETE")',ctx),true);
  for(const args of ['"","DELETE"','"old123","delete"','"old123"," DELETE"','"x".repeat(129),"DELETE"']){
    assert.equal(vm.runInContext("validDeletionConfirmation("+args+")",ctx),false);
  }
});
test("only explicit deleted response permits success",()=>{
  assert.equal(vm.runInContext('validDeletionResult({status:"deleted"})',ctx),true);
  assert.equal(vm.runInContext('validDeletionResult({status:"pending"})',ctx),false);
});
test("account mutation is password-confirmed, scoped, and no automatic replay",()=>{
  assert.match(block,/api\("\/auth\/account\/delete",\{method:"POST",body:credentials\}\)/);
  assert.match(block,/state\.pending/);assert.match(block,/canUse\(epoch\)/);
  assert.match(block,/validDeletionResult\(reply\)/);assert.match(block,/signOut\(\)/);
  assert.equal((block.match(/api\("\/auth\/account\/delete"/g)||[]).length,1);
});
