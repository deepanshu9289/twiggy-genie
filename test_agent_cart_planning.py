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


if __name__ == "__main__":
    unittest.main(verbosity=2)
