"""Real authenticated HTTP management using an isolated SQLite fixture."""
import unittest
from uuid import uuid4
from fastapi.testclient import TestClient
from app.api import app
from app.conversation_database import create_conversation_tables
from app.agent_action_database import create_agent_action_tables
from app.conversation_service import begin_turn, complete_turn
from app.security import create_access_token
from app.cart_service import view_cart
from app.order_service import place_order
from test_order_preview import OrderPreviewFixture

PREFIX="/api/agent/conversations"

class TestConversationManagement(OrderPreviewFixture,unittest.TestCase):
    def setUp(self):
        super().setUp()
        create_conversation_tables()
        create_agent_action_tables()
        self.client=TestClient(app)
        self.addCleanup(self.client.close)
        self.headers={"Authorization":"Bearer "+create_access_token(self.user_id)}
        self.other_headers={"Authorization":"Bearer "+create_access_token(self.other_user_id)}

    def create(self,title="Old conversation"):
        r=self.client.post(PREFIX,json={"title":title},headers=self.headers)
        self.assertEqual(r.status_code,201,r.text)
        return r.json()

    def test_delete_owned_conversation_and_keep_commerce(self):
        conv=self.create("Old chat")
        turn=begin_turn(self.user_id,conv["id"],"Show food",str(uuid4()))["turn"]
        complete_turn(self.user_id,conv["id"],turn["id"],"Fixture reply","gemini","fixture")
        order=place_order(self.user_id,self.prepare_preview()["confirmation_id"],True)
        before=view_cart(self.user_id)
        url=PREFIX+"/"+conv["id"]
        r=self.client.delete(url,headers=self.headers)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(r.json(),{"deleted":True,"conversation_id":conv["id"]})
        self.assertEqual(r.headers["Cache-Control"],"no-store")
        self.assertEqual(self.client.get(url,headers=self.headers).status_code,404)
        self.assertEqual(view_cart(self.user_id),before)
        self.assertEqual(self.client.get("/orders/"+order["order_id"],headers=self.headers).status_code,200)

    def test_delete_requires_owner_and_authentication(self):
        conv=self.create()
        url=PREFIX+"/"+conv["id"]
        self.assertEqual(self.client.delete(url).status_code,401)
        self.assertEqual(self.client.delete(url,headers=self.other_headers).status_code,404)
        self.assertEqual(self.client.get(url,headers=self.headers).status_code,200)

    def test_running_conversation_cannot_be_deleted(self):
        conv=self.create()
        begin_turn(self.user_id,conv["id"],"show food",str(uuid4()))
        r=self.client.delete(PREFIX+"/"+conv["id"],headers=self.headers)
        self.assertEqual(r.status_code,409,r.text)

    def test_sidebar_rename_is_persisted(self):
        conv=self.create()
        url=PREFIX+"/"+conv["id"]
        r=self.client.patch(url,json={"title":"New title"},headers=self.headers)
        self.assertEqual(r.status_code,200,r.text)
        self.assertEqual(self.client.get(url,headers=self.headers).json()["title"],"New title")
        self.assertEqual(self.client.patch(url,json={"title":"Other"},headers=self.other_headers).status_code,404)
