"""experiments/vision_nav/policy.py: strict action contract and prompt construction (stdlib only)."""
import importlib.util
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

_PATH = Path(__file__).resolve().parent.parent / 'experiments' / 'vision_nav' / 'policy.py'
_spec = importlib.util.spec_from_file_location('vision_nav_policy', _PATH)
policy = importlib.util.module_from_spec(_spec)
sys.modules[_spec.name] = policy  # dataclasses resolve annotations through sys.modules
_spec.loader.exec_module(policy)


def _det(label='sofa', score=0.5, bearing=10.0, area=0.1, bottom=0.8):
    return {'label': label, 'score': score, 'bearing_deg': bearing, 'area_frac': area, 'bottom': bottom, 'box': [0, 0, 1, 1]}


def _reply(content, finish='stop'):
    return {'choices': [{'message': {'content': content}, 'finish_reason': finish}], 'usage': {'completion_tokens': 5}}


class ParseActionTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(policy.parse_action('{"action":"STOP","reason":"here"}')['action'], 'STOP')

    def test_rejections(self):
        cases = {
            'not json': 'INVALID_JSON',
            '```json\n{"action":"STOP","reason":""}\n```': 'INVALID_JSON',
            '[1]': 'NOT_OBJECT',
            '{"action":"STOP"}': 'BAD_KEYS',
            '{"action":"STOP","reason":"","speed":1}': 'BAD_KEYS',
            '{"action":"JUMP","reason":""}': 'UNKNOWN_ACTION',
            '{"action":"stop","reason":""}': 'UNKNOWN_ACTION',
            '{"action":"STOP","reason":1}': 'BAD_REASON',
            '{"action":"STOP","action":"FORWARD","reason":""}': 'DUPLICATE_KEY',
            '{"action":"STOP","reason":NaN}': 'NON_FINITE',
        }
        for text, code in cases.items():
            with self.subTest(text=text):
                with self.assertRaises(policy.PolicyError) as cm:
                    policy.parse_action(text)
                self.assertEqual(cm.exception.code, code)


class GoalViewTests(unittest.TestCase):
    def test_only_exact_label_counts(self):
        # v0.1 regression: the model accepted "reception desk" as the goal "information desk".
        self.assertIsNone(policy.goal_view('information desk', [_det('reception desk')]))
        self.assertIsNotNone(policy.goal_view('Information Desk', [_det('information desk')]))

    def test_picks_centred_target_and_sides(self):
        # v0.2 regression: steering by the largest of several sofas oscillated (+40 small vs -33 large).
        dets = [_det(bearing=13, area=0.03), _det(bearing=-33, area=0.06)]
        self.assertEqual(policy.goal_view('sofa', dets)['bearing_deg'], 13)
        dets = [_det(bearing=40, area=0.05), _det(bearing=-25, area=0.2)]
        self.assertEqual(policy.goal_view('sofa', dets)['side'], 'right')
        dets = [_det(bearing=10, area=0.02), _det(bearing=-30, area=0.5), _det(bearing=1, area=0.3)]
        gv = policy.goal_view('sofa', dets)
        self.assertEqual((gv['bearing_deg'], gv['count']), (1, 3))
        self.assertEqual(policy.goal_view('sofa', [_det(bearing=20.0)])['side'], 'ahead')
        self.assertEqual(policy.goal_view('sofa', [_det(bearing=20.1)])['side'], 'left')

    def test_ahead_window_is_wider_than_a_turn(self):
        # v0.3 regression (window 15, turn 30): a target at +15.5 became -15.2 after one turn and flipped forever.
        # Any target just outside the window must land inside it after one turn, with margin for parallax.
        self.assertGreaterEqual(2 * policy.AHEAD_DEG, policy.TURN_DEG + 5)
        self.assertEqual(policy.goal_view('sofa', [_det(bearing=15.5)])['side'], 'ahead')

    def test_blocked_forward_is_reported_in_history(self):
        p = policy.LLMPolicy()
        with patch.object(policy.LLMPolicy, '_post', return_value=_reply('{"action":"FORWARD","reason":"go"}')):
            p.decide('sofa', [])
        p.note_blocked()
        user = json.loads(p.build_messages('sofa', [])[1]['content'])
        self.assertEqual(user['history'], [{'action': 'FORWARD', 'goal_bearing': None, 'goal_near': False, 'obstacle': False, 'blocked': True}])

    def test_near_needs_bottom_and_size(self):
        # v0.4 regression: STOP at 1.08 m on bottom 0.90 / size 0.28.
        self.assertFalse(policy.goal_view('sofa', [_det(bearing=0, area=0.28, bottom=0.90)])['near'])
        self.assertFalse(policy.goal_view('sofa', [_det(bearing=0, area=0.05, bottom=1.0)])['near'])
        self.assertTrue(policy.goal_view('sofa', [_det(bearing=0, area=0.35, bottom=0.98)])['near'])

    def test_history_records_goal_near(self):
        # v0.5 regression: STOP at 1.10 m on the first near frame; v0.6 needs one more FORWARD, so history must say near.
        p = policy.LLMPolicy()
        with patch.object(policy.LLMPolicy, '_post', return_value=_reply('{"action":"FORWARD","reason":"final"}')):
            p.decide('sofa', [_det(bearing=3, area=0.5, bottom=1.0)])
        self.assertTrue(p.history[-1]['goal_near'])

    def test_goal_under_another_label_is_not_an_obstacle(self):
        # v0.7: multi-label OWLv2 reports the reception counter as both "reception desk" and "barrier".
        goal = dict(_det('reception desk', bearing=0, area=0.4, bottom=1.0), box=[0.2, 0.3, 0.8, 1.0])
        same = dict(_det('barrier', bearing=0, area=0.4, bottom=1.0), box=[0.21, 0.3, 0.8, 1.0])
        other = dict(_det('chair', bearing=-5, area=0.2, bottom=1.0), box=[0.0, 0.6, 0.3, 1.0])
        self.assertEqual(policy.obstacles_ahead('reception desk', [goal, same, other]), ['chair'])

    def test_turns_in_a_row_counts_beyond_visible_history(self):
        # v0.6 regression: 30 TURN_LEFTs in a row; the prompt showed 8 history entries so "after 12 turns" never fired.
        p = policy.LLMPolicy()
        p.history = [{'action': 'FORWARD'}] + [{'action': 'TURN_LEFT'}] * 13
        user = json.loads(p.build_messages('sofa', [])[1]['content'])
        self.assertEqual(user['turns_in_a_row'], 13)
        self.assertEqual(len(user['history']), p.history_len)

    def test_goal_memory_bridges_detector_flicker(self):
        # v0.7 OWLv2 regression: goal lost for one frame right after FORWARD toward it -> full 360 deg scan.
        p = policy.LLMPolicy()
        p.history = [{'action': 'FORWARD', 'goal_bearing': 0.5}, {'action': 'TURN_RIGHT', 'goal_bearing': None}]
        user = json.loads(p.build_messages('reception desk', [])[1]['content'])
        # FORWARD at 0.5 deg, then TURN_RIGHT (-30): the goal is now expected at +30.5, i.e. left.
        self.assertEqual(user['goal_memory'], {'steps_ago': 2, 'side': 'left', 'expected_bearing_deg': 30.5})
        p.history += [{'action': 'TURN_RIGHT', 'goal_bearing': None}] * 2
        self.assertIsNone(json.loads(p.build_messages('reception desk', [])[1]['content'])['goal_memory'])
        self.assertIsNone(p.goal_memory({'side': 'ahead'}))  # goal in view: no memory needed

    def test_goal_memory_corrects_for_turns_since(self):
        # v0.8 regression: seen at +36, turned left, memory still said "left" -> overshoot back and forth.
        p = policy.LLMPolicy()
        p.history = [{'action': 'TURN_LEFT', 'goal_bearing': 36.0}]
        self.assertEqual(p.goal_memory(None), {'steps_ago': 1, 'side': 'ahead', 'expected_bearing_deg': 6.0})

    def test_history_records_obstacle(self):
        # v0.5/v0.6 regression: turned away from a barrier, then straight back into it (detour rule needs this flag).
        p = policy.LLMPolicy()
        with patch.object(policy.LLMPolicy, '_post', return_value=_reply('{"action":"TURN_LEFT","reason":"avoid"}')):
            p.decide('sofa', [_det('barrier', bearing=0, area=0.4, bottom=1.0)])
        self.assertTrue(p.history[-1]['obstacle'])

    def test_contract_failure_keeps_raw_reply(self):
        # v0.6 regression: a BAD_REASON episode logged no reply text, so the failure could not be inspected.
        p = policy.LLMPolicy()
        long = '{"action":"STOP","reason":"' + 'x' * 600 + '"}'
        with patch.object(policy.LLMPolicy, '_post', return_value=_reply(long)):
            with self.assertRaises(policy.PolicyError) as cm:
                p.decide('sofa', [])
        self.assertEqual((cm.exception.code, cm.exception.raw), ('BAD_REASON', long))

    def test_near_goal_beats_far_goal_ahead(self):
        # v0.6 OWLv2 regression: steered at a far sofa ahead while a near one was 27 deg to the side.
        dets = [_det(bearing=-12, area=0.02, bottom=0.58), _det(bearing=27, area=0.34, bottom=1.0)]
        gv = policy.goal_view('sofa', dets)
        self.assertEqual((gv['bearing_deg'], gv['side'], gv['near']), (27, 'left', True))

    def test_obstacles_ahead(self):
        dets = [dict(_det('sofa', bearing=-8, area=0.34, bottom=1.0), box=[0.3, 0.5, 0.6, 1.0]),  # v0.4: drove into it 2x
                _det('door', bearing=40, area=0.3, bottom=1.0),        # off to the side
                _det('table', bearing=0, area=0.3, bottom=0.6),        # not close
                dict(_det('information desk', bearing=0, area=0.5, bottom=1.0), box=[0.7, 0.4, 0.9, 1.0])]  # never an obstacle
        self.assertEqual(policy.obstacles_ahead('information desk', dets), ['sofa'])
        self.assertEqual(policy.obstacles_ahead('sofa', dets[:1]), [])

    def test_prompt_carries_goal_view(self):
        p = policy.LLMPolicy()
        user = json.loads(p.build_messages('sofa', [_det('chair')])[1]['content'])
        self.assertIsNone(user['goal_view'])


class PolicyTests(unittest.TestCase):
    def test_bearing_sign_and_edges(self):
        self.assertAlmostEqual(policy.bearing_deg(0.5, 90), 0.0)
        self.assertAlmostEqual(policy.bearing_deg(0.0, 90), 45.0)   # left edge = +hfov/2
        self.assertAlmostEqual(policy.bearing_deg(1.0, 90), -45.0)

    def test_summarize_rounds_sorts_and_caps(self):
        dets = [_det(score=s / 100) for s in range(20)]
        out = policy.summarize(dets, limit=5)
        self.assertEqual(len(out), 5)
        self.assertEqual(out[0]['confidence'], 0.19)
        self.assertEqual(set(out[0]), {'label', 'confidence', 'bearing_deg', 'size', 'bottom'})

    def test_request_disables_thinking_and_uses_json_mode(self):
        p = policy.LLMPolicy()
        body = p.request_body(p.build_messages('sofa', [_det()]))
        self.assertEqual(body['chat_template_kwargs'], {'enable_thinking': False})
        self.assertEqual(body['response_format'], {'type': 'json_object'})
        user = json.loads(body['messages'][1]['content'])
        self.assertEqual(user['goal'], 'sofa')
        self.assertNotIn('box', user['detections'][0])  # policy sees summaries, never raw boxes or pixels

    def test_decide_records_history(self):
        p = policy.LLMPolicy()
        with patch.object(policy.LLMPolicy, '_post', return_value=_reply('{"action":"TURN_LEFT","reason":"search"}')):
            rec = p.decide('sofa', [_det()])
        self.assertEqual(rec['action']['action'], 'TURN_LEFT')
        self.assertEqual(p.history, [{'action': 'TURN_LEFT', 'goal_bearing': 10.0, 'goal_near': False, 'obstacle': False}])

    def test_truncated_reply_is_rejected_even_if_parseable(self):
        p = policy.LLMPolicy()
        with patch.object(policy.LLMPolicy, '_post', return_value=_reply('{"action":"STOP","reason":""}', 'length')):
            with self.assertRaises(policy.PolicyError) as cm:
                p.decide('sofa', [])
        self.assertEqual(cm.exception.code, 'TRUNCATED')
        self.assertEqual(p.history, [])


if __name__ == '__main__':
    unittest.main()
