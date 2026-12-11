import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from auth_bridge import LoginBridge, parse_callback


class CallbackTests(unittest.TestCase):
    def callback(self, state="expected"):
        return f"https://www.twitch.tv/#access_token={'a' * 30}&state={state}&token_type=bearer"

    def test_valid(self):
        self.assertEqual(parse_callback(self.callback(), "expected"), "a" * 30)

    def test_rejects_other_session(self):
        with self.assertRaises(ValueError):
            parse_callback(self.callback("attacker"), "expected")

    def test_rejects_unicode_state(self):
        with self.assertRaises(ValueError):
            parse_callback(self.callback("żółw"), "expected")

    def test_rejects_other_host(self):
        with self.assertRaises(ValueError):
            parse_callback(self.callback().replace("www.twitch.tv", "www.twitch.tv.example.com"), "expected")

    def test_rejects_http(self):
        with self.assertRaises(ValueError):
            parse_callback(self.callback().replace("https:", "http:"), "expected")

    def test_rejects_duplicate_token(self):
        with self.assertRaises(ValueError):
            parse_callback(self.callback() + "&access_token=" + "b" * 30, "expected")

    def test_rejects_missing_token(self):
        with self.assertRaises(ValueError):
            parse_callback("https://www.twitch.tv/#state=expected", "expected")

    def test_no_submission_before_login_requested(self):
        with self.assertRaises(ValueError):
            LoginBridge().submit(self.callback())

    @patch("auth_bridge.validate_token", return_value={"user_id": "123"})
    def test_token_consumed_once_and_state_invalidated(self, _validate):
        bridge = LoginBridge()
        bridge.begin()
        bridge.submit(self.callback(bridge.state))
        self.assertIsNone(bridge.snapshot()["authorize_url"])
        self.assertEqual(bridge.take_token(), "a" * 30)
        self.assertIsNone(bridge.take_token())
        with self.assertRaises(ValueError):
            bridge.submit(self.callback())


if __name__ == "__main__":
    unittest.main()
