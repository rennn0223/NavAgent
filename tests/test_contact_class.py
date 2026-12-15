"""Contact-episode definition (user decision 2026-12-15 round 11, item 3; experiments/CONDITIONS.md "Contact logging")."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments/nav2_agent"))
import contacts  # noqa: E402

FOUND = {"sim_t": 1.0, "type": "found", "other": "/World/wall", "impulse": 0.0, "min_separation": 0.01}
LOST = {"sim_t": 2.0, "type": "lost", "other": "/World/wall", "impulse": 0.0}


def pair(imp, sep):
    return {"sim_t": 2.0, "type": "pair", "other": "/World/wall", "max_impulse": imp, "min_separation": sep}


class ContactEpisodeClassTests(unittest.TestCase):
    def test_round10_wall_bump_is_contact(self):
        """Round 10 bumps: a pair with impulse 0.42-5.55 and separation <= 0 (the other wheel 0 / 0.005)."""
        ev = [FOUND, LOST, pair(0.424, -0.0), pair(0.0, 0.0052)]
        self.assertEqual(contacts.episode_class(ev), "contact")

    def test_either_condition_is_enough(self):
        self.assertEqual(contacts.episode_class([FOUND, pair(0.1, 0.02)]), "contact")
        self.assertEqual(contacts.episode_class([FOUND, pair(0.0, 0.0)]), "contact")
        self.assertEqual(contacts.episode_class([FOUND, pair(0.0, -0.001)]), "contact")

    def test_found_without_touch_is_near(self):
        self.assertEqual(contacts.episode_class([FOUND, LOST, pair(0.0, 0.013)]), "near")
        self.assertEqual(contacts.episode_class([FOUND]), "near")      # pair still open: no pair line yet

    def test_no_events_is_none(self):
        self.assertEqual(contacts.episode_class([]), "none")
        self.assertEqual(contacts.summary([])["episode_class"], "none")


if __name__ == "__main__":
    unittest.main()
