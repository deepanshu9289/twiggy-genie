"""Verify guarded add forwarding without modifying customer data."""
import unittest
from unittest.mock import patch
from app import cart_api

class CompleteStep20API(unittest.TestCase):
    def test_guarded_add(self):
        with patch.object(cart_api,"add_to_cart",return_value={}) as operation, patch.object(cart_api,"sanitize_cart_response",side_effect=lambda value:value):
            cart_api.add_cart_item_endpoint(cart_api.AddCartItemRequest(dish_id="D1",quantity=1),"fixture-user",expected_revision=7)
            operation.assert_called_once_with("fixture-user","D1",1,expected_revision=7)

    def test_legacy_add(self):
        with patch.object(cart_api,"add_to_cart",return_value={}) as operation, patch.object(cart_api,"sanitize_cart_response",side_effect=lambda value:value):
            cart_api.add_cart_item_endpoint(cart_api.AddCartItemRequest(dish_id="D1",quantity=1),"fixture-user")
            operation.assert_called_once_with("fixture-user","D1",1)
