import unittest
from unittest.mock import patch
from app.agent_numbered_selection import parse_choice, displayed_choice, resolve_numbered_selection

MODULE="app.agent_numbered_selection."
BASE={"user_id":"u","conversation_id":"c","status":"COMPLETED"}
MENU="१. Chilli Paneer (Large) [Dish ID: D0664]\nकौन सी डिश कार्ट में जोड़ना चाहेंगे?"
EVENT={"event_type":"SUCCEEDED","tool_name":"get_menu","result":{"dishes":[{"dish_id":"D0664","dish_name":"Chilli Paneer (Large)"}]}}
SOURCE={**BASE,"id":"a","position":1,"user_text":"Show paneer","assistant_text":"Here is the verified menu."}
SUMMARY={**BASE,"id":"b","position":2,"user_text":"Show again","assistant_text":MENU}
CURRENT={**BASE,"id":"c","position":3,"status":"RUNNING","user_text":"पहला वाला"}

class TestSmartNumberedSelection(unittest.TestCase):
    def test_voice_and_localized_options(self):
        for msg,i in [("option number 2",2),("पहला वाला",1),("2 wala",2),("second one",2),("विकल्प ३",3),("१",1),("dusra wala",2)]:
            self.assertEqual(parse_choice(msg),i,msg)
        for msg in ["yes","confirm","no 1","2 portions","add 2","do","change 1 to 2","yes if cheaper"]:
            self.assertIsNone(parse_choice(msg),msg)

    def test_hindi_invitation_preserves_catalog_identity(self):
        self.assertEqual(displayed_choice(MENU,1)[0],"D0664")
        self.assertEqual(displayed_choice("1. Chilli Paneer (Large) [Dish ID: D0664]\nKaunsi dish cart mein add karni hai?",1)[0],"D0664")

    def resolve(self,events):
        with patch(MODULE+"get_conversation_history",return_value={"turns":[SOURCE,SUMMARY,CURRENT]}),patch(MODULE+"list_tool_events",side_effect=lambda u,c,t,limit:events.get(t,[])):
            return resolve_numbered_selection("u","c","c","पहला वाला")

    def test_latest_displayed_summary_matches_recent_authenticated_record(self):
        selected=self.resolve({"a":[EVENT]})
        self.assertEqual(selected,"D0664")
        self.assertEqual(selected.quantity,1)

    def test_newer_catalog_read_cannot_be_overridden_by_older_record(self):
        self.assertIsNone(self.resolve({"a":[EVENT],"b":[{**EVENT,"result":{"dishes":[]}}]}))
        self.assertIsNone(self.resolve({"a":[EVENT],"b":[{**EVENT,"event_type":"FAILED"}]}))

    def test_no_authenticated_result_no_selection(self):
        self.assertIsNone(self.resolve({}))
