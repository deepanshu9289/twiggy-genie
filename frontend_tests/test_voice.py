"""Voice UI asset and permission-policy contract; no microphone access in tests."""
import unittest
from fastapi.testclient import TestClient
from app.api import app

class TestVoiceFrontend(unittest.TestCase):
    def test_same_origin_microphone_only(self):
        with TestClient(app) as client:
            response=client.get("/ui")
            policy=response.headers["permissions-policy"]
            self.assertIn("microphone=(self)",policy)
            self.assertIn("camera=()",policy)
            self.assertIn("geolocation=()",policy)
            self.assertIn("connect-src 'self'",response.headers["content-security-policy"])
    def test_controls_and_consent_notice(self):
        with TestClient(app) as client:
            page=client.get("/ui").text
            for marker in ('id="voice-mic"','id="voice-language"','value="en-IN"','value="hi-IN"','id="voice-privacy"','Review the transcript'):
                self.assertIn(marker,page)
            js=client.get("/ui/app.js").text
            self.assertIn("SpeechRecognition",js)
            self.assertIn("localService===true",js)
            self.assertIn("stopAllVoice(true)",js)
