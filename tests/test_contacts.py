"""Contact-event reader and summary (user decision 2026-12-14 round 4, item 7; prepared, not enabled)."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "experiments" / "nav2_agent"))
import contacts  # noqa: E402


class ContactTests(unittest.TestCase):
    def _file(self, evs):
        d = tempfile.mkdtemp()
        p = Path(d) / "contacts.jsonl"
        p.write_text("\n".join(json.dumps(e) for e in evs) + "\n{partial")
        return p

    def test_window_and_self_filter(self):
        p = self._file([{"sim_t": 1, "type": "found", "other": "/World/office/SM_Sofa9", "impulse": 0.5},
                        {"sim_t": 2, "type": "found", "other": "/World/Nova_Carter_ROS_1/wheel", "impulse": 1},
                        {"sim_t": 9, "type": "found", "other": "/World/office/SM_Box1", "impulse": 1}])
        ev = contacts.read_events(p, 0, 5)
        self.assertEqual([e["other"] for e in ev], ["/World/office/SM_Sofa9"])
        self.assertEqual(contacts.read_events(p.with_name("none.jsonl"), 0, 5), [])

    def test_summary_duration_and_open(self):
        ev = [{"sim_t": 1.0, "type": "found", "other": "A", "impulse": 0.2},
              {"sim_t": 1.5, "type": "lost", "other": "A", "impulse": 0.0},
              {"sim_t": 2.0, "type": "found", "other": "B", "impulse": 0.7},
              {"sim_t": 3.0, "type": "found", "other": "A", "impulse": 0.1}]
        s = contacts.summary(ev)
        self.assertEqual((s["contact_events"], s["objects"]), (3, ["A", "B"]))
        self.assertAlmostEqual(s["contact_s"], 0.5 + 1.0 + 0.0)
        self.assertEqual(s["open_at_end"], ["A", "B"])
        self.assertEqual(s["impulse_max"], 0.7)
        self.assertEqual(contacts.summary([])["contact_events"], 0)


if __name__ == "__main__":
    unittest.main()


class ContactWiringTests(unittest.TestCase):
    def test_off_by_default_everywhere(self):
        """Round 4 item 7: prepared only; simulator and runner flags default off, manifest entry only with the flag."""
        root = Path(__file__).resolve().parents[1]
        sim = (root / "scripts/navagent_sim.py").read_text()
        self.assertIn('ap.add_argument("--contacts", action="store_true"', sim)
        self.assertIn("if args.contacts and io:", sim)
        run = (root / "experiments/nav2_agent/run_m1.py").read_text()
        self.assertIn('ap.add_argument("--contacts", action="store_true"', run)
        self.assertIn("if args.contacts:   # simulator contact events", run)
        self.assertIn('manifest["contacts"]', run.split("if args.contacts:                  # absent by default")[1][:400])
        # never given to the agent
        self.assertNotIn("contacts", (root / "navagent/agent.py").read_text())
        self.assertFalse((root / "navagent/contacts.py").exists())   # evaluation side only (TruthAccessTests)

    def test_census_traverses_instance_proxies(self):
        """Round 6 item 1 (a): the office props are instanceable; their colliders live in the prototype, so the
        census must traverse instance proxies (the plain PrimRange gave 0/1097 objects with a collider)."""
        root = Path(__file__).resolve().parents[1]
        sim = (root / "scripts/navagent_sim.py").read_text()
        block = sim.split("census = {")[1].split("write_json(io / \"contacts_census.json\"")[0]
        self.assertIn("Usd.PrimRange(prim, Usd.TraverseInstanceProxies())", block)
        self.assertNotIn("for q in Usd.PrimRange(prim))", block)

