import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch, AsyncMock
from test_agent_cart_planning import CART, DISH, MODULE, CONTENTS
from app.agent_cart_planning import CartProposalPlanner, run_commerce_agent
from app.agent_approval_service import claim_pending_approval
import test_agent_approval_service as approval_tests
from test_order_preview import OrderPreviewFixture

class TestSpokenCart(unittest.IsolatedAsyncioTestCase):
    async def test_id_selection_verifies_fresh_menu(self):
        dish={**DISH,"dish_id":"D0218","restaurant_id":"R1"}
        menu={"status":"ok","restaurant":{"restaurant_id":"R1","is_open":True,"dishes":[dish]}}
        with patch(MODULE+"get_running_turn",return_value={"user_text":"dish idt 0218"}), patch(MODULE+"load_candidate",return_value=dish), patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock,side_effect=[CART,menu]) as mcp, patch(MODULE+"create_pending_approval") as save:
            answer, reads=await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D0218","quantity":1})
        self.assertIn("No change has been made",answer)
        self.assertEqual(reads,2)
        self.assertEqual(mcp.await_args_list[1].args[4],"get_menu")
        self.assertEqual(save.call_args.kwargs["cart_revision"],7)
    async def test_wrong_id_cannot_propose(self):
        with patch(MODULE+"get_running_turn",return_value={"user_text":"dish idt 0218"}), patch(MODULE+"execute_conversation_tool",new_callable=AsyncMock) as mcp, patch(MODULE+"create_pending_approval") as save:
            _,reads=await CartProposalPlanner({}).propose(NS(),"u","c","t","add_to_cart",{"dish_id":"D0808","quantity":1})
        self.assertEqual(reads,0)
        mcp.assert_not_awaited()
        save.assert_not_called()
    async def test_show_menu_routes_read_only(self):
        with patch(MODULE+"get_running_turn",return_value={"user_text":"show the menu"}), patch(MODULE+"claim_pending_approval",return_value={"status":"NONE"}), patch("app.agent_reasoning.run_read_only_agent",new_callable=AsyncMock,return_value="menu") as read:
            self.assertEqual(await run_commerce_agent("u","c","t",CONTENTS),"menu")
        self.assertFalse(read.await_args.kwargs["cart_proposals"])

# Reuse setup and helper methods without inheriting the existing test suite.
class TestNaturalApproval(OrderPreviewFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        from app.conversation_database import create_conversation_tables
        from app.agent_action_database import create_agent_action_tables
        from app.conversation_service import create_conversation
        create_conversation_tables(); create_agent_action_tables()
        self.conversation_id=create_conversation(self.user_id)["id"]
        self.proposal_text="Add two Paneer Rice items to your cart. Reply yes to approve."
    new_turn=approval_tests.TestAgentApprovalService.new_turn
    finish_turn=approval_tests.TestAgentApprovalService.finish_turn
    add_operation=approval_tests.TestAgentApprovalService.add_operation
    make_proposal=approval_tests.TestAgentApprovalService.make_proposal
    claim=approval_tests.TestAgentApprovalService.claim
    def test_natural_spoken_approval_claims_once(self):
        self.make_proposal()
        turn,result=self.claim("yes approved it")
        self.assertEqual(result["status"],"CLAIMED")
        self.assertEqual(claim_pending_approval(self.user_id,self.conversation_id,turn["id"])["status"],"ALREADY_CLAIMED")
    def test_unsafe_speech_does_not_claim(self):
        self.make_proposal()
        _,result=self.claim("yes at distance to cart")
        self.assertEqual(result["status"],"SUPERSEDED")
        self.assertNotIn("claim",result)
