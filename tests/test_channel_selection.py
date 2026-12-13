import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "app"))
from channel_policy import (
    OFFICIAL_ID, PREFERRED_IDS, OTHER_PRIORITY, is_wot_campaign, priority, should_switch,
)

DAKILLZOR_ID, CYGANZOR_ID, KAMILEATER_ID = PREFERRED_IDS[1:4]


class ChannelSelectionTests(unittest.TestCase):
    def setUp(self):
        self.official = SimpleNamespace(id=OFFICIAL_ID, eligible=True)
        self.fallback = SimpleNamespace(id=DAKILLZOR_ID, eligible=True)
        self.creator = SimpleNamespace(id=KAMILEATER_ID, eligible=True)
        self.other = SimpleNamespace(id=1, eligible=True)
        self.other_two = SimpleNamespace(id=2, eligible=True)

    def client(self, current):
        return SimpleNamespace(
            can_watch=lambda channel: channel.eligible,
            watching_channel=SimpleNamespace(get_with_default=lambda default: current),
        )

    def test_official_preempts_live_fallback(self):
        self.assertTrue(should_switch(self.client(self.fallback), self.official))

    def test_official_preempts_any_other_campaign_channel(self):
        self.assertTrue(should_switch(self.client(self.other), self.official))

    def test_fallback_does_not_preempt_eligible_official(self):
        self.assertFalse(should_switch(self.client(self.official), self.fallback))

    def test_other_channel_does_not_preempt_eligible_official(self):
        self.assertFalse(should_switch(self.client(self.official), self.other))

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

    def test_other_channel_used_when_no_preferred_qualifies(self):
        self.assertTrue(should_switch(self.client(None), self.other))

    def test_preferred_creator_preempts_other_channel(self):
        self.assertTrue(should_switch(self.client(self.other), self.creator))

    def test_equal_other_channels_do_not_flip(self):
        self.assertFalse(should_switch(self.client(self.other), self.other_two))

    def test_priority_order(self):
        channels = [self.other, self.creator, self.fallback, self.official]
        self.assertEqual(sorted(channels, key=priority),
                         [self.official, self.fallback, self.creator, self.other])
        self.assertEqual(priority(SimpleNamespace(id=CYGANZOR_ID)), 2)
        self.assertEqual(priority(self.other), OTHER_PRIORITY)


class CampaignGameTests(unittest.TestCase):
    def test_dashboard_entry_with_display_name_only(self):
        self.assertTrue(is_wot_campaign({"game": {"id": "27546", "displayName": "World of Tanks"}}))

    def test_inventory_entry_with_name(self):
        self.assertTrue(is_wot_campaign({"game": {"id": "27546", "name": "World of Tanks"}}))

    def test_other_game_rejected(self):
        self.assertFalse(is_wot_campaign({"game": {"id": "509658", "displayName": "Just Chatting"}}))

    def test_missing_game_rejected(self):
        self.assertFalse(is_wot_campaign({"game": None}))

    def test_name_used_when_id_missing(self):
        self.assertTrue(is_wot_campaign({"game": {"displayName": "World of Tanks"}}))


if __name__ == "__main__":
    unittest.main()
