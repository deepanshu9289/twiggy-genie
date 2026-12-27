import unittest
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, patch

from app.agent_action_policy import CART_ACTIONS, normalize_action_proposal
from app.agent_cart_planning import (
    CartProposalPlanner, CartProposalUnavailable, make_approval_text,
    proposal_definitions, run_commerce_agent,
)
from app.agent_mcp_client import MCPToolDefinition, READ_ONLY_TOOLS
from app.agent_reasoning import run_agent_reasoning, AgentReasoningSecurityError

MODULE = "app.agent_cart_planning."
CART = {"revision": 7, "items": [
    {"dish_id": "D1", "dish_name": "Paneer", "restaurant": "Kitchen",
     "quantity": 2, "unit_price": 100}
]}
DISH = {"dish_id": "D2", "dish_name": "Rice", "restaurant": "Kitchen", "price": 50}
CONTEXT = {"historical_references": [
    {"source_tool": "get_menu", "references": [{"dish_id": "D2"}]}
]}
CONTENTS = [{"role": "user", "parts": [{"text": "Add rice"}]}]

def operation(name, args):
    return normalize_action_proposal(name, args)

def response(*calls):
    return NS(
        usage=NS(input_tokens=1, output_tokens=1, thinking_tokens=0,
                 tool_prompt_tokens=0, total_tokens=2, reported=True),
        model_version="test-model", function_calls=calls, text="Answer",
        model_content={"role": "model", "parts": []},
    )

class TestCartProposalText(unittest.TestCase):
    def test_definitions_are_cart_only(self):
        definitions = proposal_definitions()
        self.assertEqual({d.name for d in definitions}, CART_ACTIONS)
        for d in definitions:
            self.assertFalse(d.input_schema["additionalProperties"])
            self.assertNotIn("confirm", d.input_schema["properties"])
            self.assertNotIn("expected_revision", d.input_schema["properties"])

    def test_add(self):
        text = make_approval_text(operation("add_to_cart", {"dish_id":"D2","quantity":3}), CART, DISH)
        self.assertIn("Add 3", text)
        self.assertIn("Rice", text)
        self.assertIn("Rs. 50", text)
        self.assertIn("No change has been made", text)

    def test_update_absolute(self):
        text = make_approval_text(operation("update_cart_quantity", {"dish_id":"D1","quantity":3}), CART)
        self.assertIn("from 2 to 3", text)

    def test_remove(self):
        text = make_approval_text(operation("remove_from_cart", {"dish_id":"D1"}), CART)
        self.assertIn("Remove all 2", text)

    def test_replace_preserves_quantity(self):
        text = make_approval_text(operation("replace_cart_item", {"old_dish_id":"D1","new_dish_id":"D2"}), CART, DISH)
        self.assertIn("and add 2", text)

    def test_clear(self):
        text = make_approval_text(operation("clear_cart", {}), CART)
        self.assertIn("across 1 dishes", text)

    def test_missing_item(self):
        with self.assertRaises(CartProposalUnavailable):
            make_approval_text(operation("remove_from_cart", {"dish_id":"D9"}), CART)

    def test_bad_revision(self):
        with self.assertRaises(CartProposalUnavailable):
            make_approval_text(operation("clear_cart", {}), {**CART,"revision":True})

    def test_mismatched_candidate(self):
        with self.assertRaises(CartProposalUnavailable):
            make_approval_text(operation("add_to_cart", {"dish_id":"D9"}), CART, DISH)

class TestCartProposalPlanner(unittest.IsolatedAsyncioTestCase):
    async def test_persists_exact_text_and_revision_only(self):
        planner = CartProposalPlanner(CONTEXT)
        with patch(MODULE+"get_running_turn", return_value={"user_text":"Add rice to my cart"}), \
             patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, return_value=CART) as mcp, \
             patch(MODULE+"load_candidate", return_value=DISH), \
             patch(MODULE+"create_pending_approval") as save:
            text, reads = await planner.propose(NS(), "u", "c", "t", "add_to_cart", {"dish_id":"D2"})
        self.assertEqual(reads, 1)
        self.assertEqual(mcp.await_args.args[4:], ("view_cart", {}))
        self.assertEqual(save.call_args.args[4], text)
        self.assertEqual(save.call_args.kwargs["cart_revision"], 7)

    async def test_ungrounded_dish_never_saved(self):
        with patch(MODULE+"get_running_turn", return_value={"user_text":"Add rice to my cart"}), \
             patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, return_value=CART), \
             patch(MODULE+"load_candidate") as lookup, patch(MODULE+"create_pending_approval") as save:
            text, _ = await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D9"})
        self.assertIn("retrieved menu", text)
        lookup.assert_not_called()
        save.assert_not_called()

    async def test_exact_customer_id_is_refreshed_from_real_menu_contract(self):
        candidate = {**DISH, "restaurant_id": "R1"}
        menu = {"status": "ok", "restaurant": {"restaurant_id": "R1",
                "is_open": True, "dishes": [DISH]}}
        planner = CartProposalPlanner({})
        with patch(MODULE+"get_running_turn", return_value={"user_text":"Add dish D2 to my cart"}), \
             patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, side_effect=[CART, menu]) as mcp, \
             patch(MODULE+"load_candidate", return_value=candidate), \
             patch(MODULE+"create_pending_approval") as save:
            text, reads = await planner.propose(NS(), "u", "c", "t", "add_to_cart", {"dish_id":"D2"})
        self.assertIn("No change has been made", text)
        self.assertEqual(reads, 2)
        self.assertEqual(mcp.await_args_list[1].args[4:], ("get_menu", {"restaurant_id":"R1","query":"Rice","limit":100}))
        self.assertEqual(save.call_args.kwargs["cart_revision"], 7)
        self.assertEqual(save.call_args.args[4], text)

    async def test_explicit_id_missing_from_refreshed_menu_not_saved(self):
        candidate = {**DISH, "restaurant_id":"R1"}
        for menu in (
            {"status":"restaurant_closed","restaurant":{"restaurant_id":"R1","is_open":False,"dishes":[DISH]}},
            {"status":"ok","restaurant":{"restaurant_id":"R2","is_open":True,"dishes":[DISH]}},
            {"status":"ok","restaurant":{"restaurant_id":"R1","is_open":True,"dishes":[]}},
            {"status":"ok","restaurant":{"restaurant_id":"R1","is_open":True,"dishes":[{**DISH,"price":99}]}},
        ):
            with self.subTest(menu=menu), \
                 patch(MODULE+"get_running_turn", return_value={"user_text":"Add D2"}), \
                 patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, side_effect=[CART,menu]), \
                 patch(MODULE+"load_candidate", return_value=candidate), \
                 patch(MODULE+"create_pending_approval") as save:
                text, reads = await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D2"})
            self.assertIn("could not be verified",text)
            self.assertEqual(reads,2)
            save.assert_not_called()

    async def test_partial_id_does_not_authorize_lookup(self):
        with patch(MODULE+"get_running_turn", return_value={"user_text":"Add D22"}), \
             patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, return_value=CART), \
             patch(MODULE+"load_candidate") as lookup, patch(MODULE+"create_pending_approval") as save:
            text, reads = await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D2"})
        self.assertIn("retrieved menu",text)
        self.assertEqual(reads,1)
        lookup.assert_not_called()
        save.assert_not_called()

    async def test_explicit_id_cannot_bypass_diet_or_allergens(self):
        with patch(MODULE+"get_running_turn", return_value={"user_text":"Add D2"}), \
             patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, return_value=CART) as mcp, \
             patch(MODULE+"load_candidate", side_effect=CartProposalUnavailable("Not suitable.")), \
             patch(MODULE+"create_pending_approval") as save:
            text, reads = await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D2"})
        self.assertEqual(text,"Not suitable.")
        self.assertEqual(reads,1)
        mcp.assert_awaited_once()
        save.assert_not_called()

    async def test_model_cannot_inject_confirmation(self):
        with patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock) as mcp, \
             patch(MODULE+"create_pending_approval") as save:
            _, reads = await CartProposalPlanner({}).propose(NS(),"u","c","t","clear_cart",{"confirm":True})
        self.assertEqual(reads, 0)
        mcp.assert_not_awaited()
        save.assert_not_called()

    async def test_safety_rejection_never_saved(self):
        with patch(MODULE+"get_running_turn", return_value={"user_text":"Add rice to my cart"}), \
             patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, return_value=CART), \
             patch(MODULE+"load_candidate", side_effect=CartProposalUnavailable("Not suitable.")), \
             patch(MODULE+"create_pending_approval") as save:
            text, _ = await CartProposalPlanner(CONTEXT).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D2"})
        self.assertEqual(text, "Not suitable.")
        save.assert_not_called()

class TestCartReasoning(unittest.IsolatedAsyncioTestCase):
    def definitions(self):
        return [MCPToolDefinition(name=n, description=n, input_schema={"type":"object"}, output_schema={"type":"object"}) for n in READ_ONLY_TOOLS]

    async def run_loop(self, calls, planner):
        provider = NS(generate=AsyncMock(return_value=response(*calls)))
        result = await run_agent_reasoning(provider, NS(user_id="u"),"u","c","t",
                                           CONTENTS,self.definitions(),proposal_planner=planner)
        return result

    async def test_proposal_not_dispatched(self):
        planner = NS(propose=AsyncMock(return_value=("Exact approval text",1)))
        with patch("app.agent_reasoning.execute_conversation_tool",new_callable=AsyncMock) as mcp:
            result = await self.run_loop([NS(name="add_to_cart",arguments={"dish_id":"D2"})],planner)
        self.assertEqual(result.assistant_text,"Exact approval text")
        self.assertEqual(result.tool_calls,1)
        planner.propose.assert_awaited_once()
        mcp.assert_not_awaited()

    async def test_mixed_batch_never_dispatched(self):
        planner = NS(propose=AsyncMock())
        with patch("app.agent_reasoning.execute_conversation_tool",new_callable=AsyncMock) as mcp:
            result = await self.run_loop([NS(name="clear_cart",arguments={}),
                                          NS(name="view_cart",arguments={})],planner)
        self.assertIn("one cart change",result.assistant_text)
        planner.propose.assert_not_awaited()
        mcp.assert_not_awaited()

    async def test_order_write_not_permitted(self):
        with self.assertRaises(AgentReasoningSecurityError):
            await self.run_loop([NS(name="place_order",arguments={})],NS())

class TestApprovalRouting(unittest.IsolatedAsyncioTestCase):
    async def run_route(self, user_text, claim, execution=None):
        with patch(MODULE+"get_running_turn",return_value={"user_text":user_text}), \
             patch(MODULE+"claim_pending_approval",return_value=claim), \
             patch(MODULE+"execute_approved_cart_action",new_callable=AsyncMock,return_value=execution) as dispatch, \
             patch("app.agent_tool_activity.list_tool_events",return_value=[]), \
             patch("app.agent_reasoning.run_read_only_agent",new_callable=AsyncMock,return_value="planned") as planner:
            result = await run_commerce_agent("u","c","t",CONTENTS)
        return result, dispatch, planner

    async def test_yes_without_proposal(self):
        result, dispatch, planner = await self.run_route("yes",{"status":"NONE"})
        self.assertIn("no current proposal",result.assistant_text)
        dispatch.assert_not_awaited()
        planner.assert_not_awaited()

    async def test_reject(self):
        result, dispatch, planner = await self.run_route("no",{"status":"REJECTED"})
        self.assertIn("rejected",result.assistant_text)
        dispatch.assert_not_awaited()
        planner.assert_not_awaited()

    async def test_claimed_success(self):
        claim = NS(approval_id="a",operation=operation("clear_cart",{}))
        result, dispatch, planner = await self.run_route("yes",{"status":"CLAIMED","claim":claim},
            {"status":"SUCCEEDED","cart":{"total_quantity":0,"subtotal":0}})
        self.assertIn("updated successfully",result.assistant_text)
        dispatch.assert_awaited_once_with("u","c","t","a",endpoint=None)
        planner.assert_not_awaited()

    async def test_unknown_not_replayed(self):
        claim = NS(approval_id="a",operation=operation("clear_cart",{}))
        result, dispatch, planner = await self.run_route("yes",{"status":"CLAIMED","claim":claim},
            {"status":"UNKNOWN"})
        self.assertIn("could not be verified",result.assistant_text)
        dispatch.assert_awaited_once()
        planner.assert_not_awaited()

    async def test_new_request_routes_to_planner(self):
        result, dispatch, planner = await self.run_route("add rice",{"status":"NONE"})
        self.assertEqual(result,"planned")
        dispatch.assert_not_awaited()
        self.assertTrue(planner.await_args.kwargs["cart_proposals"])

from test_order_preview import OrderPreviewFixture

class TestPersistentCartPlanning(OrderPreviewFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        from app.conversation_database import create_conversation_tables
        from app.agent_action_database import create_agent_action_tables
        create_conversation_tables()
        create_agent_action_tables()

    def test_real_persisted_proposal_and_claim(self):
        import asyncio
        from uuid import uuid4
        from app.cart_service import add_to_cart, view_cart
        from app.conversation_service import create_conversation, begin_turn, complete_turn
        from app.agent_approval_service import claim_pending_approval

        self.prepare_address()
        add_to_cart(self.user_id, "D1", 1)
        original = view_cart(self.user_id)
        conversation = create_conversation(self.user_id, "Cart planning test")
        conversation_id = conversation["id"]
        first = begin_turn(self.user_id, conversation_id, "Clear cart", str(uuid4()))["turn"]
        with patch(MODULE+"execute_conversation_tool", new_callable=AsyncMock, return_value=original):
            answer, reads = asyncio.run(CartProposalPlanner({}).propose(
                NS(user_id=self.user_id), self.user_id, conversation_id, first["id"], "clear_cart", {}
            ))
        self.assertEqual(reads, 1)
        self.assertEqual(view_cart(self.user_id), original)
        complete_turn(self.user_id, conversation_id, first["id"], answer, "gemini", "test-model")
        second = begin_turn(self.user_id, conversation_id, "yes", str(uuid4()))["turn"]
        claimed = claim_pending_approval(self.user_id, conversation_id, second["id"])
        self.assertEqual(claimed["status"], "CLAIMED")
        self.assertEqual(claimed["claim"].operation.tool_name, "clear_cart")
        self.assertEqual(claimed["claim"].cart_revision, original["revision"])
        self.assertEqual(view_cart(self.user_id), original)


class TestNumberedDishSelection(unittest.TestCase):
    ANSWER = (
        "3. **Chilli Paneer (Large)** – ₹231 (Rating: 3.5) [Dish ID: D0672] "
        "4. **Chilli Paneer (Large)** – ₹277 (Rating: 3.3) [Dish ID: D0664]\n"
        "Would you like to add any of these to your cart? Please let me know your preferred dish and quantity."
    )

    def test_production_number_survives_read_only_rating_comparison(self):
        from app.agent_numbered_selection import resolve_numbered_selection
        module = "app.agent_numbered_selection."
        shared = {"user_id":"u", "conversation_id":"c", "status":"COMPLETED"}
        first = {**shared, "id":"menu", "position":1, "user_text":"Paneer under 300", "assistant_text":self.ANSWER}
        compare = {**shared, "id":"compare", "position":2, "user_text":"Which one has the highest rating?",
                   "assistant_text":"The first dish has the highest rating. Which dish would you like to add to your cart?"}
        now = {**shared, "id":"now", "position":3, "status":"RUNNING", "user_text":"4"}
        event = {"event_type":"SUCCEEDED","tool_name":"get_menu","result":{"dishes":[
            {"dish_id":"D0664","dish_name":"Chilli Paneer (Large)"}]}}
        def resolve(mid, events):
            with patch(module+"get_conversation_history",return_value={"turns":[first,mid,now]}), \
                 patch(module+"list_tool_events",side_effect=lambda u,c,t,**kw: [event] if t=="menu" else events):
                return resolve_numbered_selection("u","c","now","4")
        chosen = resolve(compare, [])
        self.assertEqual(chosen, "D0664")
        self.assertEqual(chosen.source_text, "Paneer under 300")
        self.assertEqual(chosen.quantity, 1)
        self.assertIsNone(resolve(compare, [{"tool_name":"add_to_cart","event_type":"SUCCEEDED"}]))
        self.assertIsNone(resolve(compare, [{"tool_name":"search_restaurants","event_type":"FAILED"}]))
        self.assertIsNone(resolve({**compare,"user_text":"Find pizza"}, []))
        self.assertIsNone(resolve({**compare,"user_id":"other"}, []))
        self.assertIsNone(resolve({**compare,"assistant_text":"1. Another dish. Which dish would you like to add to your cart?"}, []))
        self.assertIsNone(resolve({**compare,"status":"FAILED"}, []))

    def test_number_selects_correct_duplicate_name(self):
        from app.agent_numbered_selection import displayed_choice, parse_choice
        self.assertEqual(displayed_choice(self.ANSWER,4)[0],"D0664")
        self.assertEqual(displayed_choice(self.ANSWER,3)[0],"D0672")
        self.assertEqual(parse_choice("option 4"),4)
        self.assertIsNone(parse_choice("yes"))
        self.assertIsNone(parse_choice("4 units"))

    def test_duplicate_number_and_no_invitation_rejected(self):
        from app.agent_numbered_selection import displayed_choice
        self.assertIsNone(displayed_choice(self.ANSWER.replace("3.","4.",1),4))
        self.assertIsNone(displayed_choice(self.ANSWER.split("Would you")[0],4))
        self.assertIsNone(displayed_choice(self.ANSWER,5))

    def test_resolves_only_previous_authenticated_tool_result(self):
        from app.agent_numbered_selection import resolve_numbered_selection
        module = "app.agent_numbered_selection."
        previous = {"id":"previous","status":"COMPLETED","position":1,"user_id":"u","conversation_id":"c",
                    "assistant_text":self.ANSWER}
        current = {"id":"current","status":"RUNNING","position":2,"user_id":"u","conversation_id":"c","user_text":"4"}
        event = {"event_type":"SUCCEEDED","tool_name":"get_menu","result":{"dishes":[
            {"dish_id":"D0664","dish_name":"Chilli Paneer (Large)"}]}}
        with patch(module+"get_conversation_history",return_value={"turns":[previous,current]}), \
             patch(module+"list_tool_events",return_value=[event]):
            self.assertEqual(resolve_numbered_selection("u","c","current","4"),"D0664")
        for bad in ({**event,"event_type":"FAILED"},
                    {**event,"tool_name":"place_order"},
                    {**event,"result":{"dishes":[{"dish_id":"D0672","dish_name":"Chilli Paneer (Large)"}]}},
                    {**event,"result":{"dishes":[{"dish_id":"D0664","dish_name":"Chicken"}]}}):
            with patch(module+"get_conversation_history",return_value={"turns":[previous,current]}), \
                 patch(module+"list_tool_events",return_value=[bad]):
                self.assertIsNone(resolve_numbered_selection("u","c","current","4"))
        with patch(module+"get_conversation_history",return_value={"turns":[{**previous,"user_id":"other"},current]}), \
             patch(module+"list_tool_events",return_value=[event]):
            self.assertIsNone(resolve_numbered_selection("u","c","current","4"))


class TestNumberedProposal(unittest.IsolatedAsyncioTestCase):
    async def test_number_is_one_unit_and_needs_approval(self):
        with patch(MODULE+"get_running_turn",return_value={"user_text":"4"}), \
             patch(MODULE+"resolve_numbered_selection",return_value="D2"), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,return_value=CART) as mcp, \
             patch(MODULE+"load_candidate",return_value=DISH), \
             patch(MODULE+"create_pending_approval") as save:
            text,reads=await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D2","quantity":1})
        self.assertIn("Add 1",text)
        self.assertIn("No change has been made",text)
        self.assertEqual(reads,1)
        self.assertEqual(mcp.await_args.args[4:],("view_cart",{}))
        self.assertEqual(save.call_args.kwargs["cart_revision"],7)

    async def test_number_cannot_authorize_wrong_dish_or_quantity_or_action(self):
        for name,args in (
            ("add_to_cart",{"dish_id":"D9","quantity":1}),
            ("add_to_cart",{"dish_id":"D2","quantity":4}),
            ("remove_from_cart",{"dish_id":"D2"}),
        ):
            with patch(MODULE+"get_running_turn",return_value={"user_text":"4"}), \
                 patch(MODULE+"resolve_numbered_selection",return_value="D2"), \
                 patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock) as mcp, \
                 patch(MODULE+"create_pending_approval") as save:
                text,reads=await CartProposalPlanner({}).propose(NS(),"u","c","t",name,args)
            self.assertEqual(reads,0)
            mcp.assert_not_awaited()
            save.assert_not_called()



class TestAffirmativeDishSelection(unittest.TestCase):
    ANSWER = ("Here are the details for **Chole Bhature (Regular)** (Dish ID: **D0811**) from "
              "**Tadka Express 33**: Price ₹184, allergens: gluten. No order has been placed. "
              "Let me know if you would like to add this to your cart!")

    def test_single_invitation_parse(self):
        from app.agent_affirmative_selection import single_dish_invitation
        self.assertEqual(single_dish_invitation(self.ANSWER)[0],"D0811")
        self.assertIsNone(single_dish_invitation(self.ANSWER.replace("add this to your cart","place an order")))
        self.assertIsNone(single_dish_invitation(self.ANSWER+" Another dish D0812."))
        self.assertIsNone(single_dish_invitation(self.ANSWER+" Reply yes to approve."))

    def test_verified_reference_from_recent_same_conversation(self):
        from app.agent_affirmative_selection import resolve_affirmative_selection
        module = "app.agent_affirmative_selection."
        source={"id":"source","status":"COMPLETED","position":1,"user_id":"u","conversation_id":"c"}
        previous={**source,"id":"previous","position":2,"assistant_text":self.ANSWER}
        current={**source,"id":"current","status":"RUNNING","position":3,"user_text":"yes"}
        event={"event_type":"SUCCEEDED","tool_name":"get_menu","result":{"dishes":[
            {"dish_id":"D0811","dish_name":"Chole Bhature (Regular)"}]}}
        with patch(module+"get_conversation_history",return_value={"turns":[source,previous,current]}), \
             patch(module+"list_tool_events",side_effect=lambda u,c,t,**kw: [event] if t=="source" else []):
            self.assertEqual(resolve_affirmative_selection("u","c","current","yes"),"D0811")
        for bad in ({**event,"event_type":"FAILED"}, {**event,"tool_name":"place_order"},
                    {**event,"result":{"dishes":[{"dish_id":"D0811","dish_name":"Chicken"}]}}):
            with patch(module+"get_conversation_history",return_value={"turns":[source,previous,current]}), \
                 patch(module+"list_tool_events",return_value=[bad]):
                self.assertIsNone(resolve_affirmative_selection("u","c","current","yes"))
        with patch(module+"get_conversation_history",return_value={"turns":[source,{**previous,"user_id":"other"},current]}), \
             patch(module+"list_tool_events",return_value=[event]):
            self.assertIsNone(resolve_affirmative_selection("u","c","current","yes"))

    def test_misspelled_affirmative_and_numbered_selection(self):
        from app.agent_language import single_item_selection_reply
        from app.agent_numbered_selection import parse_choice
        for text in ("yess", "yes, add it", "sure", "okay"):
            self.assertTrue(single_item_selection_reply(text))
        for text in ("yes if cheaper", "no", "add five", "yes but change it"):
            self.assertFalse(single_item_selection_reply(text))
        self.assertEqual(parse_choice("optin 4 please"), 4)
        self.assertEqual(parse_choice("pick 4"), 4)
        self.assertIsNone(parse_choice("4 portions"))

    def test_second_yes_after_non_invitation_does_not_restart(self):
        from app.agent_affirmative_selection import resolve_affirmative_selection
        module="app.agent_affirmative_selection."
        prev={"id":"previous","status":"COMPLETED","position":1,"user_id":"u","conversation_id":"c",
              "assistant_text":"Cart updated successfully. No order has been placed."}
        current={**prev,"id":"current","status":"RUNNING","position":2,"user_text":"yes"}
        with patch(module+"get_conversation_history",return_value={"turns":[prev,current]}), \
             patch(module+"list_tool_events") as events:
            self.assertIsNone(resolve_affirmative_selection("u","c","current","yes"))
        events.assert_not_called()


class TestAffirmativeProposal(unittest.IsolatedAsyncioTestCase):
    async def test_yes_creates_only_revision_bound_proposal(self):
        with patch(MODULE+"get_running_turn",return_value={"id":"t","user_text":"yes"}), \
             patch(MODULE+"resolve_affirmative_selection",return_value="D2"), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,return_value=CART) as mcp, \
             patch(MODULE+"load_candidate",return_value=DISH), \
             patch(MODULE+"create_pending_approval") as save:
            text,reads=await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D2","quantity":1})
        self.assertIn("No change has been made",text)
        self.assertEqual(reads,1)
        self.assertEqual(mcp.await_args.args[4:],("view_cart",{}))
        self.assertEqual(save.call_args.kwargs["cart_revision"],7)

    async def test_misspelled_yes_creates_proposal_only(self):
        with patch(MODULE+"get_running_turn",return_value={"id":"t","user_text":"yess"}), \
             patch(MODULE+"resolve_affirmative_selection",return_value="D2"), \
             patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,return_value=CART) as mcp, \
             patch(MODULE+"load_candidate",return_value=DISH), \
             patch(MODULE+"create_pending_approval") as save:
            text,reads=await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D2","quantity":1})
        self.assertEqual(reads,1)
        self.assertIn("No change has been made",text)
        self.assertEqual(mcp.await_args.args[4:],("view_cart",{}))
        self.assertEqual(save.call_args.kwargs["cart_revision"],7)

    async def test_yes_cannot_authorize_wrong_dish_or_quantity_or_action(self):
        for name,args in (("add_to_cart",{"dish_id":"D9","quantity":1}),
                          ("add_to_cart",{"dish_id":"D2","quantity":4}),
                          ("remove_from_cart",{"dish_id":"D2"})):
            with patch(MODULE+"get_running_turn",return_value={"id":"t","user_text":"yes"}), \
                 patch(MODULE+"resolve_affirmative_selection",return_value="D2"), \
                 patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock) as mcp, \
                 patch(MODULE+"create_pending_approval") as save:
                text,reads=await CartProposalPlanner({}).propose(NS(),"u","c","t",name,args)
            self.assertEqual(reads,0)
            mcp.assert_not_awaited()
            save.assert_not_called()




class TestVerifiedMenuComparison(unittest.TestCase):
    def setUp(self):
        from app.agent_menu_comparison import compare_previous_menu
        self.compare = compare_previous_menu
        self.shared = {"user_id":"u","conversation_id":"c","status":"COMPLETED"}
        self.menu = {**self.shared,"id":"menu","position":1,"user_text":"Paneer under 300",
                     "assistant_text":"1. Kadai Paneer [Dish ID: D1] - Rs. 277 (Rating: 4.1)\n"
                       "2. Paneer Tikka [Dish ID: D2] - Rs. 184 (Rating: 4.8)\n"
                       "Which dish would you like to add to your cart?"}
        self.result={"status":"ok","restaurants":[{"name":"Kitchen","is_open":True,"dishes":[
            {"dish_id":"D1","dish_name":"Kadai Paneer","price":277,"rating":4.1,"prep_minutes":10,"spice_level":2},
            {"dish_id":"D2","dish_name":"Paneer Tikka","price":184,"rating":4.8,"prep_minutes":20,"spice_level":4},
            {"dish_id":"D3","dish_name":"Secret other dish","price":10,"rating":5.0,"prep_minutes":1,"spice_level":0}]}]}
        self.event={"tool_name":"search_restaurants","event_type":"SUCCEEDED","result":self.result}

    def run_comparison(self, question="Which one has the highest rating?", *, menu=None, events=None, middle=()):
        menu = self.menu if menu is None else menu
        events = [self.event] if events is None else events
        now={**self.shared,"id":"now","position":2+len(middle),"status":"RUNNING","user_text":question}
        path="app.agent_menu_comparison."
        with patch(path+"get_conversation_history",return_value={"turns":[menu,*middle,now]}), \
             patch(path+"list_tool_events",side_effect=lambda u,c,t,**kw: events if t=="menu" else []):
            return self.compare("u","c","now",question)

    def test_highest_rating_uses_displayed_only_and_not_model_claim(self):
        self.menu["assistant_text"]=self.menu["assistant_text"].replace("Rating: 4.1","Rating: 5.0")
        answer=self.run_comparison()
        self.assertIn("option 2: Paneer Tikka",answer)
        self.assertIn("4.8/5",answer)
        self.assertNotIn("D3",answer)
        self.assertNotIn("D1",answer)

    def test_price_and_preparation_and_spice(self):
        for question,expected in [("Which of these is cheapest?","D2"),("Which one has the lowest price?","D2"),
                                  ("Which dish is fastest?","D1"),("Which option is least spicy?","D1")]:
            with self.subTest(question=question):
                self.assertIn("[Dish ID: "+expected+"]",self.run_comparison(question))

    def test_tie_is_not_arbitrarily_selected(self):
        self.result["restaurants"][0]["dishes"][0]["rating"]=4.8
        answer=self.run_comparison()
        self.assertIn("D1",answer); self.assertIn("D2",answer); self.assertIn("tied",answer)

    def test_missing_or_inconsistent_evidence_fails_closed(self):
        from app.agent_menu_comparison import UNAVAILABLE
        for change in ("remove","bool","closed","name","failed"):
            import copy
            event=copy.deepcopy(self.event)
            restaurant=event["result"]["restaurants"][0]
            dish=restaurant["dishes"][1]
            if change=="remove": del dish["rating"]
            elif change=="bool": dish["rating"]=True
            elif change=="closed": restaurant["is_open"]=False
            elif change=="name": dish["dish_name"]="Different name"
            else: event["event_type"]="FAILED"
            with self.subTest(change=change):
                self.assertEqual(self.run_comparison(events=[event]),UNAVAILABLE)

    def test_history_boundaries(self):
        from app.agent_menu_comparison import UNAVAILABLE
        for menu in ({**self.menu,"user_id":"other"},{**self.menu,"status":"FAILED"},{**self.menu,"position":0}):
            self.assertEqual(self.run_comparison(menu=menu),UNAVAILABLE)
        self.assertEqual(self.run_comparison(events=[self.event,{"tool_name":"add_to_cart","event_type":"SUCCEEDED"}]),UNAVAILABLE)
        self.assertEqual(self.run_comparison(middle=[{**self.shared,"id":"mid","position":2,"user_text":"Find pizza","assistant_text":"Pizza"}]),UNAVAILABLE)

    def test_non_comparisons_not_intercepted(self):
        for query in ("Find the highest rated paneer in Mumbai","Which one is cheapest and order it",
                      "Which one has the highest rating? Add it","Do not compare the cheapest",
                      "Which one is cheapest if it has no dairy"):
            self.assertIsNone(self.run_comparison(query))

    def test_comparison_chain_preserves_number_and_source_constraints(self):
        from app.agent_numbered_selection import resolve_numbered_selection
        mid={**self.shared,"id":"mid","position":2,"user_text":"Which one has the highest rating?",
             "assistant_text":self.run_comparison()}
        self.assertIn("D2",self.run_comparison("Which one is cheapest?",middle=[mid]))
        now={**self.shared,"id":"now","position":3,"status":"RUNNING","user_text":"1"}
        path="app.agent_numbered_selection."
        with patch(path+"get_conversation_history",return_value={"turns":[self.menu,mid,now]}), \
             patch(path+"list_tool_events",side_effect=lambda u,c,t,**kw: [self.event] if t=="menu" else []):
            selected=resolve_numbered_selection("u","c","now","1")
        self.assertEqual(selected,"D1")
        self.assertEqual(selected.source_text,"Paneer under 300")

    def test_reference_after_comparison_uses_unique_winner(self):
        from app.agent_contextual_selection import resolve_contextual_selection
        mid={**self.shared,"id":"mid","position":2,"user_text":"Which one has the highest rating?",
             "assistant_text":self.run_comparison()}
        for query,ident in [("add that item","D2"),("Kadai Paneer","D1")]:
            now={**self.shared,"id":"now","position":3,"status":"RUNNING","user_text":query}
            path="app.agent_contextual_selection."
            with patch(path+"get_conversation_history",return_value={"turns":[self.menu,mid,now]}), \
                 patch(path+"list_tool_events",side_effect=lambda u,c,t,**kw: [self.event] if t=="menu" else []):
                selected=resolve_contextual_selection("u","c","now",query)
            self.assertEqual(selected.selection.dish.dish_id,ident)
            self.assertEqual(selected.selection.source_text,"Paneer under 300")


class TestVerifiedComparisonRouting(unittest.IsolatedAsyncioTestCase):
    async def test_comparison_never_calls_model_or_mutation(self):
        query="Which one has the highest rating?"
        with patch(MODULE+"get_running_turn",return_value={"id":"t","user_text":query}), \
             patch(MODULE+"claim_pending_approval",return_value={"status":"NONE"}), \
             patch("app.agent_menu_comparison.compare_previous_menu",return_value="Verified comparison") as compare, \
             patch("app.agent_reasoning.run_read_only_agent",new_callable=AsyncMock) as model, \
             patch(MODULE+"execute_approved_cart_action",new_callable=AsyncMock) as mutation:
            response=await run_commerce_agent("u","c","t",CONTENTS)
        self.assertEqual(response.assistant_text,"Verified comparison")
        self.assertEqual(response.tool_calls,0)
        compare.assert_called_once_with("u","c","t",query)
        model.assert_not_awaited();mutation.assert_not_awaited()


if __name__ == "__main__":
    unittest.main(verbosity=2)
