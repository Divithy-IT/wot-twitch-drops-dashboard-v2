import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from channel_policy import OFFICIAL_ID, FALLBACK_ID, priority, should_switch


class ChannelSelectionTests(unittest.TestCase):
    def setUp(self):
        self.official = SimpleNamespace(id=OFFICIAL_ID, eligible=True)
        self.fallback = SimpleNamespace(id=FALLBACK_ID, eligible=True)

    def client(self, current):
        return SimpleNamespace(
            can_watch=lambda channel: channel.eligible,
            watching_channel=SimpleNamespace(get_with_default=lambda default: current),
        )

    def test_official_preempts_live_fallback(self):
        self.assertTrue(should_switch(self.client(self.fallback), self.official))

    def test_fallback_does_not_preempt_eligible_official(self):
        self.assertFalse(should_switch(self.client(self.official), self.fallback))

    def test_official_without_eligible_drops_does_not_preempt(self):
        self.official.eligible = False
        self.assertFalse(should_switch(self.client(self.fallback), self.official))

    def test_fallback_resumes_when_official_no_longer_qualifies(self):
        self.official.eligible = False
        self.assertTrue(should_switch(self.client(self.official), self.fallback))

    def test_start_fallback_when_nothing_watched(self):
        self.assertTrue(should_switch(self.client(None), self.fallback))

    def test_no_switch_to_unavailable_fallback(self):
        self.fallback.eligible = False
        self.assertFalse(should_switch(self.client(None), self.fallback))

    def test_official_sort_order(self):
        self.assertEqual(sorted([self.fallback, self.official], key=priority),
                         [self.official, self.fallback])
