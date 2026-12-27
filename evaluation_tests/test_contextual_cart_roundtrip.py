"""Real cart/approval database, with read-only MCP boundary mocked.
Requires the project dependencies. No provider charges or real orders.
"""
import asyncio
import unittest
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import patch, AsyncMock
from uuid import uuid4

from test_order_preview import OrderPreviewFixture
from app.conversation_database import create_conversation_tables
from app.agent_action_database import create_agent_action_tables
from app.conversation_service import create_conversation, begin_turn, complete_turn
from app.agent_tool_activity import start_tool_event, finish_tool_event
from app.cart_service import view_cart
from app.agent_cart_planning import run_commerce_agent
from app.agent_approval_service import claim_pending_approval

CATALOG={"status":"ok","restaurant":{"restaurant_id":"R1","name":"Test Restaurant","is_open":True,
          "dishes":[{"dish_id":"D1","dish_name":"Paneer Rice","price":100,"spice_level":2}]}}
ANSWER="1. Paneer Rice [Dish ID: D1] — Rs. 100 from Test Restaurant. Which dish would you like to add to your cart?"

class TestContextualCartRoundTrip(OrderPreviewFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        create_conversation_tables();create_agent_action_tables()
        self.c=create_conversation(self.user_id)["id"]
    def begin(self,msg):return begin_turn(self.user_id,self.c,msg,str(uuid4()))["turn"]
    def finish(self,t,msg):complete_turn(self.user_id,self.c,t["id"],msg,"gemini","test-model")
    def seed_menu(self):
        t=self.begin("Paneer rice for me")
        e=start_tool_event(self.user_id,self.c,t["id"],"get_menu")
        finish_tool_event(self.user_id,self.c,t["id"],e["id"],True,CATALOG,1)
        self.finish(t,ANSWER)
    def test_name_proposal_claims_reaffirmation_exactly_once(self):
        self.prepare_address()
        self.seed_menu()
        original=view_cart(self.user_id)
        t=self.begin("Paneer Rice")
        @asynccontextmanager
        async def client(*args,**kwargs):
            yield SimpleNamespace(user_id=self.user_id)
        async def read_tool(*args):
            tool=args[4]
            if tool=="view_cart":return view_cart(self.user_id)
            if tool=="get_menu":return CATALOG
            raise AssertionError("Mutation not permitted in proposal")
        with patch("app.agent_mcp_client.open_agent_mcp_session",client),patch("app.agent_cart_planning.execute_conversation_tool",new_callable=AsyncMock,side_effect=read_tool) as tools:
            result=asyncio.run(run_commerce_agent(self.user_id,self.c,t["id"],[{"role":"user","parts":[{"text":"Paneer Rice"}]}]))
        self.assertIn("No change has been made",result.assistant_text)
        self.assertEqual([c.args[4] for c in tools.await_args_list],["view_cart","get_menu"])
        self.assertEqual(view_cart(self.user_id),original)
        self.finish(t,result.assistant_text)
        approval=self.begin("I said yes")
        claim=claim_pending_approval(self.user_id,self.c,approval["id"])
        self.assertEqual(claim["status"],"CLAIMED")
        self.assertEqual(claim["claim"].operation.arguments,{"dish_id":"D1","quantity":1})
        self.assertEqual(claim_pending_approval(self.user_id,self.c,approval["id"])["status"],"ALREADY_CLAIMED")
        self.assertEqual(view_cart(self.user_id),original)
