"""Numbered selection regression: formats, retry recovery, strict provenance."""
import unittest
from unittest.mock import patch
from app.agent_numbered_selection import (
    displayed_choice, resolve_numbered_selection, LEGACY_NUMBERED_HELP,
    NUMBERED_SELECTION_HELP, MAX_HISTORY,
)

MODULE = "app.agent_numbered_selection."
BASE = {"user_id": "u", "conversation_id": "c", "status": "COMPLETED"}
MENU = (
    "1) **Chilli Paneer (Large)** - Rs. 231 (**Dish ID:** D0672)\n"
    "**2.** Chilli Paneer (Large) - Rs. 277 [**Dish ID:** D0664]\n"
    "Which dish would you like to add?"
)
EVENT = {"event_type": "SUCCEEDED", "tool_name": "get_menu", "result": {
    "dishes": [{"dish_id": "D0672", "dish_name": "Chilli Paneer (Large)"},
               {"dish_id": "D0664", "dish_name": "Chilli Paneer (Large)"}]
}}


def turn(position, text, answer=None, **kw):
    return {**BASE, "id": str(position), "position": position, "user_text": text,
            "assistant_text": answer, **kw}


def choose(history, events=None):
    if events is None:
        events = {"1": [EVENT]}
    current = history[-1]
    with patch(MODULE + "get_conversation_history", return_value={"turns": history[-MAX_HISTORY:]}), \
         patch(MODULE + "list_tool_events", side_effect=lambda u,c,t,limit: events.get(t, [])):
        return resolve_numbered_selection("u", "c", current["id"], current["user_text"])


class TestNumberedRecovery(unittest.TestCase):
    def test_markdown_and_parentheses(self):
        self.assertEqual(displayed_choice(MENU, 1)[0], "D0672")
        self.assertEqual(displayed_choice(MENU, 2)[0], "D0664")

    def test_escaped_markdown_and_inline_options(self):
        answer = r"1\. \*\*Chilli Paneer (Large)\*\* [Dish ID: D0672] 2. Chilli Paneer (Large) [Dish ID: D0664] Would you like to add any to your cart?"
        self.assertEqual(displayed_choice(answer, 2)[0], "D0664")

    def test_bare_labeled_id(self):
        self.assertEqual(displayed_choice("1. Chilli Paneer (Large) — Dish ID: D0672. Choose a numbered dish.", 1)[0], "D0672")

    def test_recovers_after_two_clarifications(self):
        result = choose([turn(1,"Show dishes",MENU), turn(2,"1",LEGACY_NUMBERED_HELP),
                         turn(3,"1",NUMBERED_SELECTION_HELP), turn(4,"1",status="RUNNING")])
        self.assertEqual(result, "D0672")
        self.assertEqual(result.quantity, 1)

    def test_quantity_retained(self):
        result = choose([turn(1,"Chilli Paneer for two",MENU),
                         turn(2,"2",LEGACY_NUMBERED_HELP),turn(3,"2",status="RUNNING")])
        self.assertEqual(result,"D0664")
        self.assertEqual(result.quantity, 2)

    def test_unrelated_turn_is_not_skipped(self):
        self.assertIsNone(choose([turn(1,"Show dishes",MENU),turn(2,"Show orders","No orders"),
                                  turn(3,"1",status="RUNNING")]))

    def test_newer_menu_never_falls_back_to_old_menu(self):
        self.assertIsNone(choose([turn(1,"Show dishes",MENU),
                                  turn(2,"Show something else",MENU.replace("1)","3)")),
                                  turn(3,"1",status="RUNNING")], {"1":[EVENT],"2":[EVENT]}))

    def test_wrong_id_or_wrong_name_is_rejected(self):
        for bad in (MENU.replace("D0672","D9999"),MENU.replace("Chilli Paneer","Chicken Biryani")):
            self.assertIsNone(choose([turn(1,"Show dishes",bad),turn(2,"1",status="RUNNING")]))

    def test_no_evidence_or_failed_tool(self):
        for events in ({}, {"1":[{**EVENT,"event_type":"FAILED"}]}):
            self.assertIsNone(choose([turn(1,"Show dishes",MENU),turn(2,"1",status="RUNNING")],events))

    def test_clarification_with_tool_activity_not_skipped(self):
        self.assertIsNone(choose([turn(1,"Show dishes",MENU),turn(2,"1",LEGACY_NUMBERED_HELP),
                                 turn(3,"1",status="RUNNING")], {"1":[EVENT],"2":[EVENT]}))

    def test_other_customer_and_gap_rejected(self):
        for wrong in (turn(2,"1",LEGACY_NUMBERED_HELP,user_id="other"),
                      turn(2,"1",LEGACY_NUMBERED_HELP,conversation_id="other"),
                      turn(2,"1",LEGACY_NUMBERED_HELP,status="FAILED"),
                      turn(4,"1",LEGACY_NUMBERED_HELP)):
            self.assertIsNone(choose([turn(1,"Show dishes",MENU),wrong,turn(3,"1",status="RUNNING")]))

    def test_multiple_ids_or_duplicate_number_or_no_invite(self):
        self.assertIsNone(displayed_choice(MENU.replace("D0672)","D0672) D9999"),1))
        self.assertIsNone(displayed_choice(MENU.replace("2.","1."),1))
        self.assertIsNone(displayed_choice(MENU.split("Which dish")[0],1))

    def test_bounded_recovery(self):
        history=[turn(1,"Show dishes",MENU)]
        history.extend(turn(i,"1",LEGACY_NUMBERED_HELP) for i in range(2,MAX_HISTORY+2))
        history.append(turn(MAX_HISTORY+2,"1",status="RUNNING"))
        self.assertIsNone(choose(history))


if __name__ == "__main__":
    unittest.main()
