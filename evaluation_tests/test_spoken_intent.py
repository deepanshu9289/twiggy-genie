import unittest
from app.agent_spoken_intent import classify_customer_approval, explicit_dish_selection, read_only_menu_request

class TestSpokenIntent(unittest.TestCase):
    def test_natural_approvals(self):
        for phrase in ("yes approved it", "Yes, approve it!", "yes i approve it", "confirm it", "yes confirm this order", "हाँ कर दो", "haan kar do"):
            with self.subTest(phrase=phrase):
                self.assertEqual(classify_customer_approval(phrase), "APPROVE")
    def test_unsafe_approvals(self):
        for phrase in ("yes at distance to cart", "yes but change it", "yes if cheaper", "yes?", '"yes approve it"', "yes do not order", "confirm it tomorrow", "yess", "okay"):
            with self.subTest(phrase=phrase):
                self.assertEqual(classify_customer_approval(phrase), "AMBIGUOUS")
    def test_spoken_dish_ids(self):
        for phrase in ("dish idt 0218","dish id 0218","Dish ID: D0218","d 0218","D0218","please dish number 0218"):
            with self.subTest(phrase=phrase):
                self.assertEqual(explicit_dish_selection(phrase),"D0218")
    def test_id_ambiguity(self):
        for phrase in ("0218","1","D0218 or D0808","don't add D0218","dish idt 0218 and 0808","yes D0218","dish id 0218?", "dish id 218 2"):
            with self.subTest(phrase=phrase):
                self.assertIsNone(explicit_dish_selection(phrase))
    def test_read_only_menu(self):
        for phrase in ("show the menu","show me the menu","please display restaurant menu","list menu"):
            self.assertTrue(read_only_menu_request(phrase))
        for phrase in ("show menu and add paneer", "clear menu", "show menu then cancel order"):
            self.assertFalse(read_only_menu_request(phrase))
