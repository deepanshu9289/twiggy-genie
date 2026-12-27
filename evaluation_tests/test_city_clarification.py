import unittest
from app.agent_meal_constraints import CITY_CLARIFICATION, resume_city_search
import test_agent_reasoning as base

SAMPLE="Find paneer dishes under 300 rupees."
def message(role,text):
    return {"role":role,"parts":[{"text":text}]}

class TestCityClarification(base.TestAgentReasoning):
    async def test_missing_city_is_not_empty_search(self):
        self.contents=[message("user",SAMPLE)]
        self.execute_tool.return_value={"status":"requires_city","city":"","restaurants":[]}
        provider=self.make_provider([
            self.make_response(calls=[("search_restaurants",{"query":"paneer","max_price":500})]),
            self.make_response(text="No food found.")
        ])
        result=await self.run_engine(provider)
        self.assertEqual(result.assistant_text,CITY_CLARIFICATION)
        self.assertEqual(self.execute_tool.await_args.args[-1]["max_price"],300)

    async def test_city_reply_preserves_budget_and_city(self):
        self.contents=[message("user",SAMPLE),message("model",CITY_CLARIFICATION),message("user","Delhi")]
        self.execute_tool.return_value={"status":"ok","city":"Delhi","restaurants":[
            {"name":"Test Kitchen","city":"Delhi","is_open":True,"dishes":[
              {"dish_id":"D1","dish_name":"Kadai Paneer","price":277},
              {"dish_id":"D2","dish_name":"Paneer Tikka","price":409}]},
            {"name":"Wrong City","city":"Mumbai","is_open":True,"dishes":[
              {"dish_id":"D3","dish_name":"Paneer Tikka","price":150}]}]}
        provider=self.make_provider([
            self.make_response(calls=[("search_restaurants",{"query":"paneer","city":"Mumbai","max_price":500})]),
            self.make_response(text="Here are matches.")
        ])
        result=await self.run_engine(provider)
        args=self.execute_tool.await_args.args[-1]
        self.assertEqual(args["city"],"Delhi")
        self.assertEqual(args["max_price"],300)
        self.assertIn("D1",result.assistant_text)
        self.assertNotIn("D2",result.assistant_text)
        self.assertNotIn("D3",result.assistant_text)

    async def test_genuine_empty_search_still_reports_no_matches(self):
        self.contents=[message("user",SAMPLE)]
        self.execute_tool.return_value={"status":"no_matches","city":"Delhi","restaurants":[]}
        provider=self.make_provider([
            self.make_response(calls=[("search_restaurants",{"query":"paneer","city":"Delhi"})]),
            self.make_response(text="No food found.")])
        result=await self.run_engine(provider)
        self.assertIn("could not find",result.assistant_text)
        self.assertNotIn("Which city",result.assistant_text)

    def test_no_unrelated_or_unsupported_city_carryover(self):
        self.assertEqual(resume_city_search([message("user",SAMPLE),message("model","Other answer"),message("user","Delhi")]),("",""))
        self.assertEqual(resume_city_search([message("user",SAMPLE),message("model",CITY_CLARIFICATION),message("user","Hapur")]),("",""))
        self.assertEqual(resume_city_search([message("user",SAMPLE),message("model",CITY_CLARIFICATION),message("user","Delhi and add it")]),("",""))
        self.assertEqual(resume_city_search([message("user",SAMPLE),message("model",CITY_CLARIFICATION),message("user","New Delhi please")]),(SAMPLE,"Delhi"))
