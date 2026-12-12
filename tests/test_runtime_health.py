import sys
import time
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import urlopen

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from auth_bridge import LoginBridge, start_server


class RuntimeHealthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bridge = LoginBridge()
        cls.server = start_server(cls.bridge, host="127.0.0.1", port=0)
        cls.url = f"http://127.0.0.1:{cls.server.server_port}/health"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def status(self):
        try:
            with urlopen(self.url, timeout=2) as response:
                return response.status
        except HTTPError as error:
            return error.code

    def test_waiting_for_stream_with_fresh_inventory_is_healthy(self):
        self.bridge.runtime = {"ready": True, "phase": "waiting", "checked": time.time()}
        self.assertEqual(self.status(), 200)

    def test_http_server_alone_is_not_healthy(self):
        self.bridge.runtime = {"ready": False, "phase": "starting", "checked": time.time()}
        self.assertEqual(self.status(), 503)

    def test_stalled_progress_is_not_healthy(self):
        self.bridge.runtime = {"ready": True, "phase": "stalled", "checked": time.time()}
        self.assertEqual(self.status(), 503)

    def test_stale_backend_heartbeat_is_not_healthy(self):
        self.bridge.runtime = {"ready": True, "phase": "watching", "checked": time.time() - 90}
        self.assertEqual(self.status(), 503)
