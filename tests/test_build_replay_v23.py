"""Round 14 (user decision 2026-12-16, item 3): build_replay.py rebuilds m1n 0.3.0 / memory v2.1 episodes (v2.3) for
the decision-consistency pilot; v1.2 episodes are rebuilt as before."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.1_stage2"))
import build_replay as br  # noqa: E402
from navagent.agent import SYSTEM, SYSTEM_M1N  # noqa: E402


def _ep(events):
    d = Path(tempfile.mkdtemp())
    p = d / "N1_t0.jsonl"
    p.write_text("".join(json.dumps(e, ensure_ascii=False) + "\n" for e in events))
    return p


START = {"event": "start", "task": {"id": "N1", "instruction": "去沙發旁邊的植物", "start": {"x": 2.5, "y": 0.0}}}
FIND = {"event": "turn", "turn": 1, "call": {"tool": "find", "args": {"label": "plant", "near": "sofa"}, "note": "n"},
        "result": {"objects": [{"id": "P1", "label": "plant", "distance_m": 2.0}]}, "usage": {"prompt_tokens": 700}}
CE = {"event": "contract_error", "turn": 2, "detail": "unknown tool 'go'", "raw": '{"tool": "go"}',
      "usage": {"prompt_tokens": 760}}
GO = {"event": "turn", "turn": 3, "call": {"tool": "go_to", "args": {"id": "P1"}, "note": "n"},
      "result": {"status": "driving", "to": "P1", "distance_m": 2.0}, "usage": {"prompt_tokens": 800}}


class BuildReplayV23Tests(unittest.TestCase):
    def test_first_observation_uses_instruction_pose_and_m1n_prompt(self):
        """Agent.observation puts the estimated pose at the instruction (S1: spec_goal start), not the task start."""
        p = _ep([START, {"event": "spec_goal", "start": {"x": 2.513, "y": -0.004}}, FIND])
        r = br.episode_requests_v23(p, ["plant", "sofa"], SYSTEM_M1N)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]["messages"][0]["content"], SYSTEM_M1N)
        obs = json.loads(r[0]["messages"][1]["content"])
        self.assertEqual(obs["robot"], {"x": 2.51, "y": -0.0})
        self.assertEqual(obs["known_labels"], ["plant", "sofa"])
        self.assertEqual(r[0]["task"], "N1")

    def test_pose_falls_back_to_find_shadow_then_samples(self):
        p = _ep([START, {"event": "find_shadow", "instruction_pose": {"x": 2.49, "y": 0.02}}, FIND])
        self.assertEqual(br.instruction_pose([json.loads(x) for x in p.read_text().splitlines()]), (2.49, 0.02))
        ev = [START, {"event": "samples", "samples": [{"ex": 2.6, "ey": 0.1}]}]
        self.assertEqual(br.instruction_pose(ev), (2.6, 0.1))

    def test_contract_error_turn_kept_with_raw_reply_and_error_message(self):
        p = _ep([START, FIND, CE, GO])
        r = br.episode_requests_v23(p, ["plant"], SYSTEM_M1N)
        self.assertEqual([x["tool"] for x in r], ["find", None, "go_to"])
        self.assertTrue(r[1]["contract_error"])
        m = r[2]["messages"]
        self.assertEqual(m[4], {"role": "assistant", "content": '{"tool": "go"}'})
        self.assertEqual(json.loads(m[5]["content"]), {"error": "CONTRACT_ERROR: unknown tool 'go'"})
        self.assertEqual(json.loads(m[2]["content"])["tool"], "find")
        self.assertEqual(r[2]["call"]["args"], {"id": "P1"})

    def test_legacy_rebuild_unchanged(self):
        """v1.2 episodes: m1 prompt, task start pose, episodes with contract errors skipped (as in B-3a)."""
        p = _ep([START, FIND])
        r = br.episode_requests(p, ["plant"])
        self.assertEqual(r[0]["messages"][0]["content"], SYSTEM)
        self.assertEqual(json.loads(r[0]["messages"][1]["content"])["robot"], {"x": 2.5, "y": 0.0})
        self.assertEqual(br.episode_requests(_ep([START, FIND, CE, GO]), ["plant"]), [])

    def test_run_setup_v23_run_uses_m1n_and_v21_labels(self):
        d = Path(tempfile.mkdtemp())
        (d / "manifest.json").write_text(json.dumps({"agent": {"toolset": "m1n"},
                                                     "memory": {"condition": "oracle", "version": "v2.1"}}))
        io = Path(tempfile.mkdtemp())
        (io / "objects.json").write_text(json.dumps({"objects": [
            {"id": "a", "label": "plant", "box": [0, 0, 1, 1], "z": [0.0, 1.0]},
            {"id": "b", "label": "printer", "box": [0, 0, 1, 1], "z": [-6.0, -5.0]},     # lower floor: dropped by v2.1
            {"id": "c", "label": "wall", "box": [0, 0, 1, 1], "z": [0.0, 1.0]}]}))     # structure: excluded
        labels, system, v23 = br.run_setup(d, io)
        self.assertEqual(labels, ["plant"])
        self.assertEqual(system, SYSTEM_M1N)
        self.assertTrue(v23)


if __name__ == "__main__":
    unittest.main()
