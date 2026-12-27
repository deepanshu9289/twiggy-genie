import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch
from app.agent_meal_constraints import parse_meal_constraints, constrained_catalog_answer
from app.agent_numbered_selection import resolve_numbered_selection, VerifiedDishSelection
from app.agent_affirmative_selection import resolve_affirmative_selection
from app.agent_cart_planning import CartProposalPlanner
from test_agent_cart_planning import MODULE, CART

DISH={"dish_id":"D1678","dish_name":"Hyderabadi Chicken Biryani","restaurant":"Kitchen","price":231}
DISH2={**DISH,"dish_id":"D2899","dish_name":"Hyderabadi Chicken Biryani (Regular)","price":286}
CONSTRAINTS=parse_meal_constraints("chicken biryani for two")
ANSWER=constrained_catalog_answer({"D1678":DISH,"D2899":DISH2},CONSTRAINTS)
PREVIOUS={"id":"previous","user_id":"u","conversation_id":"c","status":"COMPLETED","position":1,
          "user_text":"chicken biryani for two","assistant_text":ANSWER}
CURRENT={"id":"current","user_id":"u","conversation_id":"c","status":"RUNNING","position":2,"user_text":"2"}
EVENT={"event_type":"SUCCEEDED","tool_name":"search_restaurants","result":{"dishes":[DISH,DISH2]}}

class TestPortionFollowup(unittest.TestCase):
    def test_exact_search_and_subtotals(self):
        self.assertTrue(CONSTRAINTS.active)
        self.assertEqual(CONSTRAINTS.arguments({"query":"chicken biryani for two"})["query"],"hyderabadi chicken biryani")
        self.assertFalse(CONSTRAINTS.matches({**DISH,"dish_name":"Paneer Biryani"}))
        self.assertIn("2 units: Rs. 462",ANSWER)
        self.assertIn("2 units: Rs. 572",ANSWER)

    def test_number_retains_quantity(self):
        with patch("app.agent_numbered_selection.get_conversation_history",return_value={"turns":[PREVIOUS,CURRENT]}),patch("app.agent_numbered_selection.list_tool_events",return_value=[EVENT]):
            selected=resolve_numbered_selection("u","c","current","2")
        self.assertEqual(selected,"D2899")
        self.assertEqual(selected.quantity,2)

    def test_single_yes_retains_quantity(self):
        last={**PREVIOUS,"assistant_text":constrained_catalog_answer({"D1678":DISH},CONSTRAINTS)}
        now={**CURRENT,"user_text":"yes"}
        with patch("app.agent_affirmative_selection.get_conversation_history",return_value={"turns":[last,now]}),patch("app.agent_affirmative_selection.list_tool_events",return_value=[EVENT]):
            selected=resolve_affirmative_selection("u","c","current","yes")
        self.assertEqual(selected,"D1678")
        self.assertEqual(selected.quantity,2)

    def test_other_dish_cannot_inherit_quantity(self):
        other={**DISH2,"dish_name":"Paneer Biryani"}
        last={**PREVIOUS,"assistant_text":"2. Paneer Biryani [Dish ID: D2899]\nWhich dish would you like to add to your cart?"}
        event={**EVENT,"result":{"dishes":[other]}}
        with patch("app.agent_numbered_selection.get_conversation_history",return_value={"turns":[last,CURRENT]}),patch("app.agent_numbered_selection.list_tool_events",return_value=[event]):
            self.assertIsNone(resolve_numbered_selection("u","c","current","2"))

class TestPortionProposal(unittest.IsolatedAsyncioTestCase):
    async def test_preserve_two_and_reject_one(self):
        for qty in (1,2,3):
            with patch(MODULE+"get_running_turn",return_value=CURRENT),patch(MODULE+"resolve_numbered_selection",return_value=VerifiedDishSelection("D2899",2)),patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,return_value=CART) as mcp,patch(MODULE+"load_candidate",return_value=DISH2),patch(MODULE+"create_pending_approval") as save:
                answer,reads=await CartProposalPlanner({}).propose(NS(),"u","c","current","add_to_cart",{"dish_id":"D2899","quantity":qty})
                if qty==2:
                    self.assertIn("Add 2",answer)
                    self.assertIn("No change has been made",answer)
                    self.assertEqual(mcp.await_args.args[4:],("view_cart",{}))
                    save.assert_called_once()
                else:
                    self.assertEqual(reads,0)
                    mcp.assert_not_awaited()
                    save.assert_not_called()
