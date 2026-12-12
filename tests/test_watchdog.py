import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "watchdog", Path(__file__).resolve().parents[1] / "ops/miner-watchdog.py")
watchdog = importlib.util.module_from_spec(spec)
spec.loader.exec_module(watchdog)


class WatchdogTests(unittest.TestCase):
    def test_running_unhealthy_container_is_recovered(self):
        self.assertTrue(watchdog.restart_needed(
            {"Running": True, "Health": {"Status": "unhealthy"}}, 0, 1000))

    def test_stopped_container_remains_stopped(self):
        self.assertFalse(watchdog.restart_needed(
            {"Running": False, "Health": {"Status": "unhealthy"}}, 0, 1000))

    def test_healthy_container_is_not_restarted(self):
        self.assertFalse(watchdog.restart_needed(
            {"Running": True, "Health": {"Status": "healthy"}}, 0, 1000))

    def test_starting_container_is_not_restarted(self):
        self.assertFalse(watchdog.restart_needed(
            {"Running": True, "Health": {"Status": "starting"}}, 0, 1000))

    def test_restart_frequency_is_bounded(self):
        self.assertFalse(watchdog.restart_needed(
            {"Running": True, "Health": {"Status": "unhealthy"}}, 900, 1000))
