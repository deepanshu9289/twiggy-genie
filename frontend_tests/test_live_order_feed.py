"""Read-only status snapshot tests, using an isolated real SQLite database."""
import unittest
from unittest.mock import patch
from app.order_live import read_snapshot, iter_order_updates, _connections
from app.security import create_access_token
from app.order_tracking import track_order, cancel_order
from app.order_service import place_order, OrderDataIntegrityError
from app.transaction_manager import database_transaction
from app.profile_service import InactiveProfileCustomerError
from fastapi import HTTPException
from test_order_preview import OrderPreviewFixture

class OrderFeedTest(OrderPreviewFixture,unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        super().setUp()
        self.token=create_access_token(self.user_id)
    def placed(self):
        return place_order(self.user_id,self.prepare_preview()["confirmation_id"],True)["order_id"]
    def snapshot(self):
        return read_snapshot(self.user_id,self.token)
    async def test_actual_progress_and_history(self):
        oid=self.placed()
        tracked=track_order(self.user_id,oid)
        with patch("app.order_tracking.time.time",return_value=tracked["simulation_schedule"]["DELIVERED"]):
            track_order(self.user_id,oid)
        d=self.snapshot()
        self.assertEqual(d["active_count"],0)
        self.assertEqual(d["orders"][0]["status"],"DELIVERED")
        self.assertEqual(len(d["orders"][0]["history"]),5)
        self.assertEqual(set(d["orders"][0]),{"order_id","status","history"})
        self.assertEqual(read_snapshot(self.other_user_id,create_access_token(self.other_user_id))["orders"],[])
    async def test_wrong_or_expired_token(self):
        with self.assertRaises(HTTPException):read_snapshot(self.other_user_id,self.token)
        with self.assertRaises(HTTPException):read_snapshot(self.user_id,"invalid")
        with patch("app.order_live.decode_access_token",return_value=None):
            with self.assertRaises(HTTPException):self.snapshot()
    async def test_deactivation_revokes_stream(self):
        with database_transaction(write=True) as conn:
            conn.execute("UPDATE users SET is_active=0 WHERE id=?",(self.user_id,))
        with self.assertRaises(InactiveProfileCustomerError):self.snapshot()
    async def test_corrupt_history_fails_closed(self):
        oid=self.placed()
        with database_transaction(write=True) as conn:
            conn.execute("DELETE FROM order_status_events WHERE order_id=?",(oid,))
        with self.assertRaises(OrderDataIntegrityError):self.snapshot()
    async def test_cancelled_status(self):
        oid=self.placed()
        cancel_order(self.user_id,oid)
        d=self.snapshot();self.assertEqual(d["orders"][0]["status"],"CANCELLED")
        self.assertEqual(d["active_count"],0)
    async def test_disconnect_releases_capacity_and_denies_third_connection(self):
        class Request:
            async def is_disconnected(self):return False
        streams=[iter_order_updates(self.user_id,self.token,Request()) for _ in range(3)]
        try:
            self.assertIn("event: orders",await anext(streams[0]))
            self.assertIn("event: orders",await anext(streams[1]))
            self.assertIn('"code":"BUSY"',await anext(streams[2]))
            self.assertEqual(_connections[self.user_id],2)
        finally:
            for s in streams:await s.aclose()
        self.assertEqual(_connections[self.user_id],0)
