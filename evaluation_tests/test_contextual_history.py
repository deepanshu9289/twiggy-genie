"""Real isolated SQLite conversation and tool events; no external model calls."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4
from app.database import create_users_table
from app.conversation_database import create_conversation_tables
from app.agent_action_database import create_agent_action_tables
from app.conversation_service import create_conversation, begin_turn, complete_turn
from app.agent_tool_activity import start_tool_event, finish_tool_event
from app.transaction_manager import database_transaction
from app.agent_contextual_selection import resolve_contextual_selection

MENU=("Here are a few options for Kadai Paneer in Delhi:  "
      "1. Kadai Paneer (Regular) [Dish ID: D0218] - ₹409 from Dragon Express 9 "
      "2. Kadai Paneer [Dish ID: D0808] - ₹277 from Tadka Express 33 "
      "3. Kadai Paneer (Combo) [Dish ID: D2622] - ₹286 from Spice Junction 105 "
      "4. Kadai Paneer [Dish ID: D2007] - ₹272 from Sweet Kitchen 81 "
      "Which dish would you like to add to your cart?")
RECORDS={"status":"ok","restaurants":[
    {"restaurant_id":f"R{i}","name":r,"is_open":True,"dishes":[{"dish_id":d,"dish_name":n,"price":p}]}
    for i,(d,n,r,p) in enumerate([
      ("D0218","Kadai Paneer (Regular)","Dragon Express 9",409),
      ("D0808","Kadai Paneer","Tadka Express 33",277),
      ("D2622","Kadai Paneer (Combo)","Spice Junction 105",286),
      ("D2007","Kadai Paneer","Sweet Kitchen 81",272)],1)]}
HELP="Please explicitly specify the cart change you want. No change was made."
PROPOSAL='Proposed cart change: Add 1 unit(s) of "Kadai Paneer (Regular)" from "Dragon Express 9" (listed unit price: Rs. 409) [dish "D0218"] (new quantity: 1). No change has been made. Reply yes to approve this exact change.'

class TestContextualHistory(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p=patch("app.database.DB_PATH",Path(self.tmp.name)/"test.db")
        p.start(); self.addCleanup(p.stop)
        create_users_table();create_conversation_tables();create_agent_action_tables()
        self.u=str(uuid4())
        with database_transaction(write=True) as conn:
            conn.execute("INSERT INTO users(id,full_name,email,password_hash) VALUES(?,?,?,?)",(self.u,"Test User","test@example.invalid","not-a-real-hash"))
        self.c=create_conversation(self.u)["id"]
    def begin(self,text):return begin_turn(self.u,self.c,text,str(uuid4()))["turn"]
    def finish(self,turn,answer):complete_turn(self.u,self.c,turn["id"],answer,"gemini","test")
    def log(self,turn,tool,result,success=True):
        ev=start_tool_event(self.u,self.c,turn["id"],tool)
        finish_tool_event(self.u,self.c,turn["id"],ev["id"],success,result,1)
    def menu(self,records=RECORDS,question="Kadai Paneer for me",success=True):
        t=self.begin(question);self.log(t,"search_restaurants",records,success);self.finish(t,MENU)
    def resolve(self,text):
        t=self.begin(text)
        return resolve_contextual_selection(self.u,self.c,t["id"],text),t
    def test_exact_transcript_name_resolves(self):
        self.menu();r,_=self.resolve("Kadai Paneer regular")
        self.assertEqual(r.selection.dish.dish_id,"D0218")
        self.assertEqual(r.selection.quantity,1)
        self.assertEqual(r.selection.source_text,"Kadai Paneer for me")
    def test_legacy_failed_clarification_remembers_customer_selection(self):
        self.menu()
        t=self.begin("Kadai Paneer regular");self.finish(t,HELP)
        r,_=self.resolve("add to this the card")
        self.assertEqual(r.selection.dish.dish_id,"D0218")
    def test_recover_unclaimed_proposal_only_as_new_selection(self):
        self.menu()
        t=self.begin("add this dish");self.log(t,"view_cart",{"items":[]});self.finish(t,PROPOSAL)
        now=int(time.time())
        with database_transaction(write=True) as conn:
            conn.execute("""INSERT INTO agent_action_approvals
                (id,user_id,conversation_id,proposal_turn_id,tool_name,arguments_json,approval_kind,proposal_text,cart_revision,state,created_at,expires_at,resolved_at)
                VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)""",(str(uuid4()),self.u,self.c,t["id"],"add_to_cart",json.dumps({"dish_id":"D0218","quantity":1}),"ACTION",PROPOSAL,0,"SUPERSEDED",now,now+300,now))
        fail=self.begin("I said yes");self.finish(fail,HELP)
        r,_=self.resolve("add this item")
        self.assertEqual(r.selection.dish.dish_id,"D0218")
    def test_disambiguation_round_trip(self):
        self.menu();r,t=self.resolve("Kadai Paneer")
        self.assertIsNone(r.selection);self.assertIn("Sweet Kitchen 81",r.clarification)
        self.finish(t,r.clarification)
        r,_=self.resolve("Kadai Paneer from Sweet Kitchen 81")
        self.assertEqual(r.selection.dish.dish_id,"D2007")
    def test_unverified_model_menu_cannot_create_selection(self):
        t=self.begin("food");self.finish(t,MENU)
        r,_=self.resolve("Kadai Paneer regular");self.assertIsNone(r)
    def test_failed_new_search_does_not_reuse_old_menu(self):
        self.menu()
        t=self.begin("search again");self.log(t,"search_restaurants",{},False);self.finish(t,MENU)
        r,_=self.resolve("Kadai Paneer regular");self.assertIsNone(r)
    def test_unrelated_turn_is_boundary(self):
        self.menu()
        t=self.begin("hello");self.finish(t,"Hello! How can I help?")
        r,_=self.resolve("Kadai Paneer regular");self.assertIsNone(r)
    def test_source_constraints_remain_available(self):
        self.menu(question="Kadai Paneer under 500")
        r,_=self.resolve("Kadai Paneer regular");self.assertEqual(r.selection.source_text,"Kadai Paneer under 500")
