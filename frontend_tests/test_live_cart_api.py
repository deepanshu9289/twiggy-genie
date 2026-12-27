"""Route-level guard forwarding checks, without opening the customer database."""
import unittest
from unittest.mock import patch
from app import cart_api

class TestLiveCartRevisionAPI(unittest.TestCase):
    def test_update_forwards_exact_revision(self):
        with patch.object(cart_api,"update_cart_quantity",return_value={"fixture":True}) as operation, patch.object(cart_api,"sanitize_cart_response",side_effect=lambda value:value):
            result=cart_api.update_cart_item_endpoint("D1",cart_api.UpdateCartQuantityRequest(quantity=3),"fixture-user",expected_revision=7)
            operation.assert_called_once_with("fixture-user","D1",3,expected_revision=7)
            self.assertEqual(result,{"fixture":True})

    def test_remove_forwards_exact_revision(self):
        with patch.object(cart_api,"remove_from_cart",return_value={"fixture":True}) as operation, patch.object(cart_api,"sanitize_cart_response",side_effect=lambda value:value):
            cart_api.remove_cart_item_endpoint("D1","fixture-user",expected_revision=9)
            operation.assert_called_once_with("fixture-user","D1",expected_revision=9)

    def test_previous_api_remains_compatible(self):
        with patch.object(cart_api,"update_cart_quantity",return_value={}) as operation, patch.object(cart_api,"sanitize_cart_response",side_effect=lambda value:value):
            cart_api.update_cart_item_endpoint("D1",cart_api.UpdateCartQuantityRequest(quantity=2),"fixture-user",expected_revision=None)
            operation.assert_called_once_with("fixture-user","D1",2)

if __name__=="__main__":
    unittest.main()
