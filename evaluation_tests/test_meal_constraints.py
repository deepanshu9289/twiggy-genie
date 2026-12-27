import unittest
from app.agent_meal_constraints import parse_meal_constraints, matching_catalog_dishes, constrained_catalog_answer
from app.agent_numbered_selection import displayed_choice
from app.agent_affirmative_selection import single_dish_invitation
import test_agent_reasoning as reasoning_tests
import test_mcp_catalog as catalog_tests

SAMPLE="order something spicy under 300 that arrives in 30 minutes, no peanuts, I am vegetarian"
GOOD={"dish_id":"D2707","dish_name":"Pani Puri","price":92,"spice_level":3,"eta_minutes":28,"diet":"veg","allergens":["gluten"]}
LATE=dict(GOOD,dish_id="D1815",dish_name="Kadai Paneer",price=272,eta_minutes=32,spice_level=4)
MILD=dict(GOOD,dish_id="D2107",dish_name="Rava Upma",price=272,eta_minutes=21,spice_level=1)

def catalog(*dishes):
    return {"status":"ok","restaurants":[{"restaurant_id":"R109","is_open":True,"name":"Test Kitchen","dishes":list(dishes)}]}

class TestMealConstraints(unittest.TestCase):
    def test_original_intent(self):
        c=parse_meal_constraints(SAMPLE)
        self.assertEqual((c.budget,c.eta,c.min_spice),(300,30,3))
        self.assertTrue(c.matches(GOOD))
        self.assertFalse(c.matches(LATE))
        self.assertFalse(c.matches(MILD))
        self.assertFalse(c.matches(dict(GOOD,eta_minutes=None)))
        self.assertFalse(c.matches(dict(GOOD,price=301)))

    def test_time_not_money(self):
        self.assertEqual(parse_meal_constraints("food within 30 minutes").budget,None)
        self.assertEqual(parse_meal_constraints("food in 1 hour").eta,60)
        self.assertEqual(parse_meal_constraints("food below Rs. 250").budget,250)
        self.assertFalse(parse_meal_constraints("I want a mild dish, not spicy").active)
        self.assertFalse(parse_meal_constraints("track my order").active)

    def test_model_cannot_relax(self):
        c=parse_meal_constraints(SAMPLE)
        self.assertEqual(c.arguments({"query":"spicy","max_price":500,"max_eta_minutes":60}),
                         {"query":"","max_price":300,"max_eta_minutes":30,"min_spice":3})
        self.assertEqual(c.arguments({"max_price":200,"max_eta_minutes":20,"min_spice":4}),
                         {"max_price":200,"max_eta_minutes":20,"min_spice":4})

    def test_verified_output_and_selection(self):
        c=parse_meal_constraints(SAMPLE)
        dishes=matching_catalog_dishes(catalog(GOOD,LATE,MILD),c)
        answer=constrained_catalog_answer({d["dish_id"]:d for d in dishes},c)
        self.assertIn("28 minutes",answer)
        self.assertNotIn("D1815",answer)
        self.assertNotIn("D2107",answer)
        self.assertEqual(displayed_choice(answer,1)[0],"D2707")
        self.assertEqual(single_dish_invitation(answer)[0],"D2707")

    def test_empty_and_unknown_eta(self):
        c=parse_meal_constraints(SAMPLE)
        self.assertEqual(matching_catalog_dishes(catalog(dict(GOOD,eta_minutes=None)),c),[])
        self.assertIn("could not find",constrained_catalog_answer({},c))
        self.assertIn("address",constrained_catalog_answer({},c,True))

class TestMealReasoning(reasoning_tests.TestAgentReasoning):
    async def test_reported_failure_reproduction(self):
        self.contents[-1]["parts"][0]["text"]=SAMPLE
        provider=self.make_provider([
            self.make_response(calls=[("search_restaurants",{"query":"spicy","max_price":500,"max_eta_minutes":60})]),
            self.make_response(text="D1815 arrives in 32 minutes, D2107 arrives in 21 minutes.")
        ])
        self.execute_tool.return_value=catalog(GOOD,LATE,MILD)
        result=await self.run_engine(provider)
        args=self.execute_tool.await_args.args[-1]
        self.assertEqual(args["max_eta_minutes"],30)
        self.assertEqual(args["max_price"],300)
        self.assertEqual(args["min_spice"],3)
        self.assertIn("D2707",result.assistant_text)
        self.assertNotIn("D1815",result.assistant_text)
        self.assertNotIn("D2107",result.assistant_text)

class TestMealCatalog(catalog_tests.TestMCPCatalog):
    def test_min_spice_real_catalog(self):
        self.prepare_address()
        result=self.search(min_spice=3,max_eta_minutes=30,max_price=300)
        dishes=self.get_dishes(result)
        self.assertTrue(dishes)
        self.assertTrue(all(d.spice_level>=3 and d.eta_minutes<=30 and d.price<=300 for d in dishes))

if __name__=="__main__":
    unittest.main()
