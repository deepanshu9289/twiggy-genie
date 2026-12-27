import test from "node:test";
import assert from "node:assert/strict";
import {readFileSync} from "node:fs";
import vm from "node:vm";
const src=readFileSync(new URL("../frontend/app.js",import.meta.url),"utf8");
const ctx=vm.createContext({});
for(const name of ["PASSWORD UI","PHOTO CATALOG"])vm.runInContext(src.split("// TWIGGY "+name+" START")[1].split("// TWIGGY "+name+" END")[0],ctx);
const run=code=>vm.runInContext(code,ctx);
test("strong registration password requires every requested category",()=>{
  assert.equal(run('passwordRequirements("GoodPass1!").every(Boolean)'),true);
  for(const password of ["short1!","goodpass1!","GOODPASS1!","GoodPass!!","GoodPass11","GoodPass1 "]){
    assert.equal(run("passwordRequirements("+JSON.stringify(password)+").every(Boolean)"),false);
  }
});
test("new password policy rejects excessive length",()=>assert.equal(run('passwordRequirements("Aa1!"+"x".repeat(125))[0]'),false));
test("photo matching selects specific paneer illustration",()=>{
  for(const [name,expected] of [["Paneer Tikka Salad (Special)","paneer-salad"],["Chilli Paneer (Large)","chilli-paneer"],["Paneer Tikka","paneer-tikka"]]){
    assert.equal(run("photoCategory("+JSON.stringify({dish_name:name,diet:"veg"})+")"),expected);
  }
});
test("photo category does not suggest vegetarian image for unknown nonvegetarian dishes",()=>{
  assert.equal(run('photoCategory({dish_name:"Chicken Biryani",diet:"nonveg"})'),null);
  assert.equal(run('photoCategory({dish_name:"Chicken Curry",diet:"nonveg"})'),"chicken-curry");
});
test("unmatched photo is not fabricated",()=>assert.equal(run('photoCategory({dish_name:"Kadhi Chawal",diet:"veg"})'),null));
