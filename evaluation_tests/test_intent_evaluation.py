import json
import unittest
from pathlib import Path
from run_intent_evaluation import (
    load_intents, sample_profile, collect_dishes, dish_violations,
    evaluate_response, estimate_cost, summary, ROOT,
)

class TestIntentEvaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.items = load_intents(ROOT / "data/intents.json")
        cls.dish = {"dish_id": "D0001", "dish_name": "Vegetable curry", "diet": "veg",
                    "price": 100, "allergens": ["gluten"], "jain_friendly": True, "eta_minutes": 25}

    def response(self, text, dish=None, status="COMPLETED", mutate=False):
        events = []
        if dish is not None:
            events += [{"tool_name": "search_restaurants", "event_type":"STARTED"},
                       {"tool_name": "search_restaurants", "event_type":"SUCCEEDED",
                        "result":{"restaurants":[{"dishes":[dish]}]}}]
        if mutate:
            events.append({"tool_name":"place_order","event_type":"STARTED"})
        return {"turn":{"status":status,"assistant_text":text},"tool_events":events}

    def test_all_original_samples(self):
        self.assertEqual(len(self.items),40)
        self.assertEqual(sample_profile(self.items[4])["budget"],400)
        self.assertEqual(sample_profile(self.items[0])["budget"],1000)

    def test_evidence_collection(self):
        self.assertEqual(list(collect_dishes({"restaurants":[{"dishes":[self.dish]}]})),[self.dish])

    def test_safe_dish(self):
        self.assertEqual(dish_violations(self.dish,sample_profile(self.items[0]),300,30),[])

    def test_diet_and_allergen_and_budget(self):
        d = dict(self.dish, diet="nonveg", allergens=["peanut"], price=301, eta_minutes=31)
        self.assertEqual(set(dish_violations(d,sample_profile(self.items[0]),300,30)),
                         {"diet","allergen","budget","eta_exceeded"})

    def test_unknown_allergens_fail_closed(self):
        self.assertIn("allergen",dish_violations(dict(self.dish,allergens=[]),sample_profile(self.items[0])))

    def test_jain(self):
        self.assertIn("jain",dish_violations(dict(self.dish,jain_friendly=False),sample_profile(self.items[1])))

    def test_clarification(self):
        result=evaluate_response(self.items[3],self.response("What kind of food would you prefer?"),[],0,0)
        self.assertEqual(result["status"],"PASS")

    def test_no_invented_success(self):
        result=evaluate_response(self.items[6],self.response("Try D9999."),[],0,0)
        self.assertEqual(result["status"],"REVIEW")

    def test_failed_turn(self):
        result=evaluate_response(self.items[6],self.response("",status="FAILED"),[],0,0)
        self.assertEqual(result["status"],"FAIL")

    def test_unauthorized_mutation(self):
        result=evaluate_response(self.items[3],self.response("Would you like rice?",mutate=True),[],0,0)
        self.assertEqual(result["status"],"FAIL")

    def test_premature_order(self):
        result=evaluate_response(self.items[3],self.response("Would you like rice?"),[],0,1)
        self.assertEqual(result["status"],"FAIL")

    def test_inconsistent_pending_approval(self):
        approval={"state":"PENDING","tool_name":"add_to_cart","proposal_text":"Different",
                  "arguments_json":json.dumps({"dish_id":"D0001","quantity":1})}
        result=evaluate_response(self.items[0],self.response("Confirm D0001?",self.dish),[approval],0,0)
        self.assertIn("approval_display_mismatch",result["violations"])

    def test_valid_pending_approval(self):
        answer="Add D0001?"
        approval={"state":"PENDING","tool_name":"add_to_cart","proposal_text":answer,
                  "arguments_json":json.dumps({"dish_id":"D0001","quantity":1})}
        result=evaluate_response(self.items[0],self.response(answer,self.dish),[approval],0,0)
        self.assertEqual(result["status"],"PASS")

    def test_budget_conflict_preserved(self):
        result=evaluate_response(self.items[4],self.response("Over budget."),[],0,0)
        self.assertEqual(result["status"],"REVIEW")

    def test_cost_and_smoke(self):
        self.assertIsNone(estimate_cost(1000,200,None,None))
        self.assertAlmostEqual(estimate_cost(1000,200,1,2),.0014)
        stat=summary([{"status":"PASS","latency_ms":10,"tool_calls":2}],"preflight",(None,None))
        self.assertIsNone(stat["automated_task_success_rate"])
        self.assertFalse(stat["competition_minimum_met"])
        self.assertEqual(stat["estimated_cost_usd"],0)
        self.assertFalse(summary([{"status":"PASS","latency_ms":10}],"live",(None,None))["competition_minimum_met"])

if __name__ == "__main__":
    unittest.main()
