"""Actual audited DDL and isolated synthetic records. No original database changes."""
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from fastapi.testclient import TestClient
from app import database
from app.api import app
from app.security import create_access_token
from app.user_service import register_user, get_user_by_id
from app.account_deletion import delete_customer_account, AccountDeletionError

PASSWORD="TwiggyDelete@123"
def create_fixture_schema():
    # Test the current production DDL, not a missing or stale exported SQL file.
    from app.order_database import create_cart_order_tables
    from app.conversation_database import create_conversation_tables
    from app.agent_action_database import create_agent_action_tables
    database.create_tables()
    database.create_users_table()
    database.create_customer_profile_tables()
    create_cart_order_tables()
    create_conversation_tables()
    create_agent_action_tables()


def seed(conn,uid,prefix):
    p=prefix
    conn.execute("INSERT INTO customer_profiles(user_id) VALUES(?)",(uid,))
    conn.execute("""INSERT INTO customer_addresses(id,user_id,label,recipient_name,phone,address_line1,city,state,postal_code,latitude,longitude)
        VALUES(?,?,'Home','Fixture','9000000000','Fixture street','Delhi','Delhi','110001',0,0)""",(p+"address",uid))
    conn.execute("INSERT INTO carts(user_id) VALUES(?)",(uid,))
    conn.execute("INSERT INTO cart_items(user_id,dish_id,quantity) VALUES(?,'D',1)",(uid,))
    conn.execute("INSERT INTO evaluation_customers(user_id,diet_mode,requester_hash,created_at) VALUES(?,'veg','test',1)",(uid,))
    conn.execute("""INSERT INTO order_confirmations(id,user_id,cart_revision,snapshot_json,total_price,created_at,expires_at,used_at)
        VALUES(?,?,0,'{}',100,1,100,2)""",(p+"confirm",uid))
    conn.execute("""INSERT INTO orders(id,user_id,confirmation_id,status,total_price,delivery_snapshot_json)
        VALUES(?,?,?,'DELIVERED',100,'{}')""",(p+"order",uid,p+"confirm"))
    conn.execute("""INSERT INTO order_items(order_id,dish_id,restaurant_id,dish_name,restaurant_name,quantity,unit_price)
        VALUES(?,'D','R','Fixture dish','Fixture restaurant',1,100)""",(p+"order",))
    conn.execute("INSERT INTO order_status_events(order_id,status) VALUES(?,'DELIVERED')",(p+"order",))
    conn.execute("INSERT INTO agent_conversations(id,user_id,created_at,updated_at) VALUES(?,?,1,1)",(p+"conv",uid))
    for i in (1,2):
        conn.execute("""INSERT INTO agent_turns(id,conversation_id,user_id,client_request_id,position,status,user_text,assistant_text,created_at,finished_at)
            VALUES(?,?,?,?,?,'COMPLETED','fixture','done',1,2)""",(p+"turn"+str(i),p+"conv",uid,p+"request"+str(i),i))
    conn.execute("""INSERT INTO agent_action_approvals(id,user_id,conversation_id,proposal_turn_id,approval_turn_id,tool_name,arguments_json,
        approval_kind,proposal_text,state,created_at,expires_at,claimed_at,resolved_at)
        VALUES(?,?,?,?,?,'add_to_cart','{}','ACTION','fixture','SUCCEEDED',1,100,2,3)""",(p+"approval",uid,p+"conv",p+"turn1",p+"turn2"))
    conn.execute("INSERT INTO agent_action_dispatches(approval_id,reserved_at) VALUES(?,2)",(p+"approval",))
    for i,event in enumerate(("STARTED","SUCCEEDED"),1):
        conn.execute("""INSERT INTO agent_tool_events(turn_id,conversation_id,user_id,sequence,tool_name,event_type,public_summary,created_at)
            VALUES(?,?,?,?,'add_to_cart',?,'fixture',1)""",(p+"turn2",p+"conv",uid,i,event))

class TestAccountDeletion(unittest.TestCase):
    def setUp(self):
        tmp=TemporaryDirectory();self.addCleanup(tmp.cleanup)
        dbpatch=patch.object(database,"DB_PATH",Path(tmp.name)/"fixture.db");dbpatch.start();self.addCleanup(dbpatch.stop)
        create_fixture_schema()
        conn=database.get_connection()
        try:
            conn.execute("INSERT INTO restaurants(id,name,city,is_open) VALUES('R','Fixture restaurant','Delhi',1)")
            conn.execute("INSERT INTO dishes(id,restaurant_id,name,veg_type,jain_friendly,allergens,price) VALUES('D','R','Fixture dish','veg',1,'[]',100)")
            conn.commit()
        finally:conn.close()
        self.a=register_user("Fixture A","fixture-a@example.com",PASSWORD)["id"]
        self.b=register_user("Fixture B","fixture-b@example.com",PASSWORD)["id"]
        conn=database.get_connection()
        try:seed(conn,self.a,"a");seed(conn,self.b,"b");conn.commit()
        finally:conn.close()
        self.client=TestClient(app);self.addCleanup(self.client.close)
        self.headers={"Authorization":"Bearer "+create_access_token(self.a)}
    def request(self,body=None,headers=None):
        return self.client.post("/auth/account/delete",headers=self.headers if headers is None else headers,
            json={"password":PASSWORD,"confirmation":"DELETE"} if body is None else body)
    def modify(self,sql,args=()):
        conn=database.get_connection()
        try:conn.execute(sql,args);conn.commit()
        finally:conn.close()
    def assert_exists(self):self.assertIsNotNone(get_user_by_id(self.a))
    def test_unauthenticated(self):
        self.assertEqual(self.request(headers={}).status_code,401);self.assert_exists()
    def test_wrong_password(self):
        self.assertEqual(self.request({"password":"wrong","confirmation":"DELETE"}).status_code,403);self.assert_exists()
    def test_confirmation_required(self):
        self.assertEqual(self.request({"password":PASSWORD,"confirmation":"delete"}).status_code,422);self.assert_exists()
    def test_cannot_supply_target_id(self):
        self.assertEqual(self.request({"password":PASSWORD,"confirmation":"DELETE","user_id":self.b}).status_code,422);self.assert_exists()
    def test_cascade_all_owned_rows_and_old_token_revocation(self):
        response=self.request();self.assertEqual(response.status_code,200,response.text)
        self.assertEqual(response.json()["status"],"deleted")
        self.assertIsNone(get_user_by_id(self.a));self.assertIsNotNone(get_user_by_id(self.b))
        self.assertEqual(self.client.get("/auth/me",headers=self.headers).status_code,401)
        self.assertEqual(self.client.post("/auth/login",data={"username":"fixture-a@example.com","password":PASSWORD}).status_code,401)
        conn=database.get_connection()
        try:
            for table in ("customer_profiles","customer_addresses","carts","cart_items","orders","order_confirmations","evaluation_customers","agent_conversations","agent_turns","agent_tool_events","agent_action_approvals"):
                self.assertEqual(conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?",(self.a,)).fetchone()[0],0,table)
                self.assertGreater(conn.execute(f"SELECT COUNT(*) FROM {table} WHERE user_id=?",(self.b,)).fetchone()[0],0,table)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM order_items WHERE order_id='aorder'").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM order_status_events WHERE order_id='aorder'").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM agent_action_dispatches WHERE approval_id='aapproval'").fetchone()[0],0)
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM dishes").fetchone()[0],1)
            self.assertIsNone(conn.execute("PRAGMA foreign_key_check").fetchone())
        finally:conn.close()
    def test_active_order_blocks(self):
        self.modify("UPDATE orders SET status='PREPARING' WHERE id='aorder'")
        self.assertEqual(self.request().status_code,409);self.assert_exists()
    def test_running_turn_blocks(self):
        self.modify("""INSERT INTO agent_turns(id,conversation_id,user_id,client_request_id,position,status,user_text,created_at,lease_expires_at)
            VALUES('running','aconv',?,'running',3,'RUNNING','fixture',1,100)""",(self.a,))
        self.assertEqual(self.request().status_code,409);self.assert_exists()
    def test_unknown_action_blocks(self):
        self.modify("UPDATE agent_action_approvals SET state='UNKNOWN' WHERE id='aapproval'")
        self.assertEqual(self.request().status_code,409);self.assert_exists()
    def test_unresolved_tool_blocks(self):
        self.modify("""INSERT INTO agent_tool_events(turn_id,conversation_id,user_id,sequence,tool_name,event_type,public_summary,created_at)
            VALUES('aturn2','aconv',?,3,'add_to_cart','STARTED','fixture',3)""",(self.a,))
        self.assertEqual(self.request().status_code,409);self.assert_exists()
    def test_rate_limit(self):
        for _ in range(5):self.assertEqual(self.request({"password":"wrong","confirmation":"DELETE"}).status_code,403)
        self.assertEqual(self.request().status_code,429);self.assert_exists()
    def test_unknown_schema_blocks(self):
        self.modify("CREATE TABLE future_customer_data(user_id TEXT)")
        self.assertEqual(self.request().status_code,503);self.assert_exists()
    def test_rollback_on_failure(self):
        self.modify("CREATE TRIGGER fixture_abort BEFORE DELETE ON users BEGIN SELECT RAISE(ABORT,'fixture'); END")
        self.assertEqual(self.request().status_code,503);self.assert_exists()
        conn=database.get_connection()
        try:self.assertEqual(conn.execute("SELECT COUNT(*) FROM orders WHERE user_id=?",(self.a,)).fetchone()[0],1)
        finally:conn.close()
if __name__=="__main__":unittest.main(verbosity=2)
