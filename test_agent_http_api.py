"""HTTP + real isolated SQLite persistence; external Gemini/MCP runner is mocked."""
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

from fastapi.testclient import TestClient
from test_order_preview import OrderPreviewFixture
from app.api import app
from app.security import create_access_token
from app.database import get_connection
from app.conversation_database import create_conversation_tables
from app.agent_action_database import create_agent_action_tables
from app.conversation_service import begin_turn, get_conversation_history
from app.agent_tool_activity import start_tool_event, finish_tool_event
from app.agent_conversation_service import AgentTurnPersistenceError

PREFIX = "/api/agent/conversations"


class TestAgentHTTPAPI(OrderPreviewFixture, unittest.TestCase):
    def setUp(self):
        super().setUp()
        create_conversation_tables()
        create_agent_action_tables()
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer " + create_access_token(self.user_id)}
        self.other_headers = {"Authorization": "Bearer " + create_access_token(self.other_user_id)}
        self.config = patch("app.agent_conversation_service.load_ai_config",
                            return_value=SimpleNamespace(provider="gemini", model="fixture-model"))
        self.config.start()
        self.addCleanup(self.config.stop)
        self.agent = patch("app.agent_cart_planning.run_commerce_agent", new_callable=AsyncMock)
        self.runner = self.agent.start()
        self.addCleanup(self.agent.stop)
        self.runner.return_value = SimpleNamespace(assistant_text="Verified fixture reply.",
                                                    model_version="fixture-model", input_tokens=20,
                                                    output_tokens=10, latency_ms=100)

    def create(self, title="Test conversation", headers=None):
        r = self.client.post(PREFIX, json={"title": title}, headers=self.headers if headers is None else headers)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def send(self, conv, text="Show vegetarian food", key=None, headers=None, **extra):
        return self.client.post(f"{PREFIX}/{conv}/messages",
                                json={"user_text": text, "client_request_id": key or str(uuid4()), **extra},
                                headers=self.headers if headers is None else headers)

    def assert_private(self, response):
        self.assertEqual(response.headers.get("Cache-Control"), "no-store")
        self.assertEqual(response.headers.get("Pragma"), "no-cache")

    def test_router_reachable_before_root_mcp(self):
        self.assertEqual(self.client.post(PREFIX, json={}).status_code, 401)

    def test_create_default(self):
        r = self.client.post(PREFIX, json={}, headers=self.headers)
        self.assertEqual(r.status_code, 201)
        self.assertEqual(r.json()["title"], "New conversation")
        self.assertEqual(r.json()["revision"], 0)
        self.assertNotIn("user_id", r.json())
        self.assert_private(r)

    def test_create_and_retrieve(self):
        conv = self.create("Dinner plans")
        r = self.client.get(f"{PREFIX}/{conv['id']}", headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json(), conv)
        self.assert_private(r)

    def test_list_ownership(self):
        own = self.create("Mine")
        other = self.create("Other", self.other_headers)
        r = self.client.get(PREFIX, headers=self.headers)
        ids = {c["id"] for c in r.json()["conversations"]}
        self.assertIn(own["id"], ids)
        self.assertNotIn(other["id"], ids)

    def test_list_pagination(self):
        self.create("A")
        self.create("B")
        r1 = self.client.get(PREFIX+"?limit=1&offset=0", headers=self.headers)
        r2 = self.client.get(PREFIX+"?limit=1&offset=1", headers=self.headers)
        self.assertEqual(len(r1.json()["conversations"]), 1)
        self.assertEqual(len(r2.json()["conversations"]), 1)
        self.assertNotEqual(r1.json()["conversations"][0]["id"],r2.json()["conversations"][0]["id"])

    def test_invalid_list_limits(self):
        for query in ("limit=0", "limit=101", "offset=-1"):
            with self.subTest(query=query):
                self.assertEqual(self.client.get(PREFIX+"?"+query, headers=self.headers).status_code,422)

    def test_rename(self):
        c = self.create()
        r = self.client.patch(f"{PREFIX}/{c['id']}", json={"title":"Updated"}, headers=self.headers)
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["title"],"Updated")
        self.assertEqual(r.json()["id"],c["id"])

    def test_other_customer_cannot_rename(self):
        c = self.create()
        r = self.client.patch(f"{PREFIX}/{c['id']}", json={"title":"Intrusion"},headers=self.other_headers)
        self.assertEqual(r.status_code,404)
        self.assertEqual(self.client.get(f"{PREFIX}/{c['id']}",headers=self.headers).json()["title"], c["title"])

    def test_other_customer_and_missing_resource_same_error(self):
        c = self.create()
        r1 = self.client.get(f"{PREFIX}/{c['id']}",headers=self.other_headers)
        r2 = self.client.get(f"{PREFIX}/{uuid4()}",headers=self.other_headers)
        self.assertEqual((r1.status_code,r1.json()), (r2.status_code,r2.json()))
        self.assertEqual(r1.status_code,404)
        self.assert_private(r1)

    def test_invalid_uuid(self):
        r = self.client.get(PREFIX+"/invalid",headers=self.headers)
        self.assertEqual(r.status_code,422)
        self.assert_private(r)

    def test_bad_title(self):
        for title in (" ", "a"*121, 123, "\x01"):
            with self.subTest(title=title):
                r=self.client.post(PREFIX,json={"title":title},headers=self.headers)
                self.assertEqual(r.status_code,422)

    def test_extra_fields_and_private_validation(self):
        r=self.client.post(PREFIX,json={"title":"Test","user_id":self.other_user_id,
                                       "password":"do-not-echo-this"},headers=self.headers)
        self.assertEqual(r.status_code,422)
        self.assertNotIn("do-not-echo-this",r.text)
        self.assertNotIn(self.other_user_id,r.text)
        self.assert_private(r)

    def test_missing_token(self):
        r=self.client.get(PREFIX)
        self.assertEqual(r.status_code,401)
        self.assertEqual(r.headers.get("WWW-Authenticate"),"Bearer")
        self.assert_private(r)

    def test_invalid_token(self):
        r=self.client.get(PREFIX,headers={"Authorization":"Bearer invalid"})
        self.assertEqual(r.status_code,401)
        self.assert_private(r)

    def test_inactive_customer(self):
        conn=get_connection()
        try:
            conn.execute("UPDATE users SET is_active=0 WHERE id=?",(self.user_id,))
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self.client.get(PREFIX,headers=self.headers).status_code,401)

    def test_submit_success_and_real_persistence(self):
        c=self.create()
        r=self.send(c["id"])
        self.assertEqual(r.status_code,200,r.text)
        result=r.json()
        self.assertTrue(result["created"])
        self.assertEqual(result["turn"]["status"],"COMPLETED")
        self.assertEqual(result["turn"]["assistant_text"],"Verified fixture reply.")
        self.assertEqual(result["turn"]["input_tokens"],20)
        self.assertNotIn("user_id",result["turn"])
        self.assertEqual(result["tool_events"],[])
        self.runner.assert_awaited_once()
        self.assertEqual(self.runner.await_args.args[0],self.user_id)
        stored=get_conversation_history(self.user_id,c["id"])["turns"]
        self.assertEqual(len(stored),1)
        self.assertEqual(stored[0]["id"],result["turn"]["id"])
        self.assert_private(r)

    def test_idempotency_completed(self):
        c=self.create()
        key=str(uuid4())
        first=self.send(c["id"],key=key)
        again=self.send(c["id"],key=key)
        self.assertEqual(again.status_code,200)
        self.assertFalse(again.json()["created"])
        self.assertEqual(first.json()["turn"],again.json()["turn"])
        self.runner.assert_awaited_once()

    def test_idempotency_conflicting_text(self):
        c=self.create()
        key=str(uuid4())
        self.send(c["id"],text="First",key=key)
        r=self.send(c["id"],text="Other",key=key)
        self.assertEqual(r.status_code,409)
        self.runner.assert_awaited_once()

    def test_running_duplicate_is_202(self):
        c=self.create()
        key=str(uuid4())
        stored=begin_turn(self.user_id,c["id"],"Show menu",key)["turn"]
        r=self.send(c["id"],text="Show menu",key=key)
        self.assertEqual(r.status_code,202)
        self.assertFalse(r.json()["created"])
        self.assertEqual(r.json()["turn"]["id"],stored["id"])
        self.runner.assert_not_awaited()

    def test_overlapping_request_is_conflict(self):
        c=self.create()
        begin_turn(self.user_id,c["id"],"Existing",str(uuid4()))
        r=self.send(c["id"],text="Other")
        self.assertEqual(r.status_code,409)
        self.runner.assert_not_awaited()

    def test_cross_customer_submit_rejected(self):
        c=self.create()
        r=self.send(c["id"],headers=self.other_headers)
        self.assertEqual(r.status_code,404)
        self.runner.assert_not_awaited()

    def test_reject_malformed_message(self):
        c=self.create()
        for text in (" ", "a"*4001, 1, "\x01"):
            with self.subTest(text=type(text).__name__):
                self.assertEqual(self.send(c["id"],text=text).status_code,422)
        self.runner.assert_not_awaited()

    def test_reject_invalid_request_id(self):
        c=self.create()
        self.assertEqual(self.send(c["id"],key="invalid key").status_code,422)
        self.runner.assert_not_awaited()

    def test_reject_client_authorization_override(self):
        c=self.create()
        for extra in ({"user_id":self.other_user_id},{"endpoint":"http://127.0.0.1:1/mcp"},
                      {"commerce_enabled":False},{"confirmation_id":"fake"}, {"confirm":True}):
            with self.subTest(extra=tuple(extra)):
                self.assertEqual(self.send(c["id"],**extra).status_code,422)
        self.runner.assert_not_awaited()

    def test_failed_turn_is_persisted_without_exception_details(self):
        c=self.create()
        self.runner.side_effect=RuntimeError("PRIVATE_PROVIDER_TOKEN")
        r=self.send(c["id"])
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["turn"]["status"],"FAILED")
        self.assertEqual(r.json()["turn"]["failure_code"],"INTERNAL_ERROR")
        self.assertNotIn("PRIVATE_PROVIDER_TOKEN",r.text)

    def test_uncertain_persistence_503(self):
        c=self.create()
        with patch("app.agent_api.submit_commerce_message",new_callable=AsyncMock,
                   side_effect=AgentTurnPersistenceError("private detail")):
            r=self.send(c["id"])
        self.assertEqual(r.status_code,503)
        self.assertEqual(r.json()["detail"]["code"],"TURN_OUTCOME_UNCERTAIN")
        self.assertNotIn("private detail",r.text)
        self.assert_private(r)

    def test_history_order_and_limit(self):
        c=self.create()
        for text in ("First","Second","Third"):
            self.assertEqual(self.send(c["id"],text=text).status_code,200)
        r=self.client.get(f"{PREFIX}/{c['id']}/history?limit=2",headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual([t["user_text"] for t in r.json()["turns"]],["Second","Third"])

    def test_history_cross_owner(self):
        c=self.create()
        self.assertEqual(self.client.get(f"{PREFIX}/{c['id']}/history",headers=self.other_headers).status_code,404)

    def test_turn_lookup_and_cross_conversation(self):
        c=self.create()
        other=self.create("Second")
        turn=self.send(c["id"]).json()["turn"]
        url=f"{PREFIX}/{c['id']}/turns/{turn['id']}"
        self.assertEqual(self.client.get(url,headers=self.headers).json(),turn)
        self.assertEqual(self.client.get(url,headers=self.other_headers).status_code,404)
        self.assertEqual(self.client.get(f"{PREFIX}/{other['id']}/turns/{turn['id']}",headers=self.headers).status_code,404)

    def test_public_trace_pagination_and_privacy(self):
        c=self.create()
        async def tool_runner(user_id, conversation_id, turn_id, contents, endpoint=None):
            started=start_tool_event(user_id,conversation_id,turn_id,"get_menu")
            finish_tool_event(user_id,conversation_id,turn_id,started["id"],True,
                              {"items":[{"dish_id":"D1","dish_name":"Rice","price":100}],
                               "confirmation_id":"SECRET_CONFIRMATION","user_id":user_id},12)
            return SimpleNamespace(assistant_text="Menu retrieved.",model_version="fixture-model",
                                   input_tokens=1,output_tokens=1,latency_ms=12)
        self.runner.side_effect=tool_runner
        result=self.send(c["id"]).json()
        self.assertEqual(len(result["tool_events"]),2)
        self.assertNotIn("SECRET_CONFIRMATION",str(result))
        self.assertNotIn("user_id",str(result))
        base=f"{PREFIX}/{c['id']}/turns/{result['turn']['id']}/events"
        first=self.client.get(base+"?limit=1",headers=self.headers).json()
        second=self.client.get(base+f"?limit=1&after_sequence={first['next_after_sequence']}",headers=self.headers).json()
        self.assertEqual(first["events"][0]["event_type"],"STARTED")
        self.assertEqual(second["events"][0]["event_type"],"SUCCEEDED")
        self.assertEqual(second["events"][0]["result"]["items"][0]["dish_id"],"D1")
        self.assertEqual(self.client.get(base,headers=self.other_headers).status_code,404)

    def test_public_turn_redacts_user_credentials(self):
        c=self.create()
        secret="Bearer "+"A"*35
        response=self.send(c["id"],text="My credential is "+secret)
        self.assertEqual(response.status_code,200)
        self.assertNotIn(secret,response.text)
        self.assertIn("credential omitted",response.json()["turn"]["user_text"])
        stored=get_conversation_history(self.user_id,c["id"])["turns"][0]
        self.assertIn(secret,stored["user_text"])

    def test_recovery_rejects_active_lease(self):
        c=self.create()
        turn=begin_turn(self.user_id,c["id"],"Running",str(uuid4()))["turn"]
        url=f"{PREFIX}/{c['id']}/turns/{turn['id']}/recover"
        self.assertEqual(self.client.post(url,headers=self.headers).status_code,409)
        self.assertEqual(self.client.post(url,headers=self.other_headers).status_code,404)

    def test_recover_expired_turn_without_replay(self):
        c=self.create()
        turn=begin_turn(self.user_id,c["id"],"Running",str(uuid4()))["turn"]
        with patch("app.conversation_service.time.time",return_value=turn["lease_expires_at"]+1):
            r=self.client.post(f"{PREFIX}/{c['id']}/turns/{turn['id']}/recover",headers=self.headers)
        self.assertEqual(r.status_code,200)
        self.assertEqual(r.json()["status"],"FAILED")
        self.assertEqual(r.json()["failure_code"],"TURN_LEASE_EXPIRED")
        self.runner.assert_not_awaited()

    def test_recovery_does_not_close_unresolved_mutation(self):
        c=self.create()
        turn=begin_turn(self.user_id,c["id"],"Running",str(uuid4()))["turn"]
        start_tool_event(self.user_id,c["id"],turn["id"],"add_to_cart")
        with patch("app.conversation_service.time.time",return_value=turn["lease_expires_at"]+1):
            r=self.client.post(f"{PREFIX}/{c['id']}/turns/{turn['id']}/recover",headers=self.headers)
        self.assertEqual(r.status_code,409)
        self.assertEqual(self.client.get(f"{PREFIX}/{c['id']}/turns/{turn['id']}",headers=self.headers).json()["status"],"RUNNING")


if __name__=="__main__":
    unittest.main(verbosity=2)
