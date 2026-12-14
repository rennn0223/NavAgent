"""Clearance geometry for the post-hoc safety analysis (user request 2026-12-14 round 3, item 6)."""
import math
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.3" / "diag"))
import clearance as cl  # noqa: E402


class ClearanceTests(unittest.TestCase):
    def test_gap_in_front(self):
        # robot at origin facing +x: front edge at x = 0.14; box starts at x = 0.5
        self.assertAlmostEqual(cl.clearance(0, 0, 0, (0.5, -1, 1, 1)), 0.36, places=6)

    def test_gap_behind_depends_on_yaw(self):
        box = (-1.0, -1, -0.8, 1)                     # behind: rear edge at -0.607
        self.assertAlmostEqual(cl.clearance(0, 0, 0, box), 0.8 - 0.607, places=6)
        self.assertAlmostEqual(cl.clearance(0, 0, math.pi, box), 0.8 - 0.14, places=6)   # turned around

    def test_overlap_is_negative_penetration(self):
        self.assertAlmostEqual(cl.clearance(0, 0, 0, (0.1, -1, 1, 1)), -0.04, places=6)

    def test_corner_to_corner_diagonal(self):
        # box corner at (0.14 + 0.3, 0.25 + 0.4): nearest points are the corners, gap 0.5
        self.assertAlmostEqual(cl.clearance(0, 0, 0, (0.44, 0.65, 2, 2)), 0.5, places=6)

    def test_rotated_rectangle_corner_inside_box_edge(self):
        # rotated 45 deg: the front-left corner reaches x = (0.14 - 0.25) cos45 ... check against brute force
        yaw = math.radians(45)
        box = (0.3, 0.3, 1.0, 1.0)
        brute = min(math.hypot(max(box[0] - px, 0, px - box[2]), max(box[1] - py, 0, py - box[3]))
                    for px, py in (self._edge_points(yaw)))
        self.assertAlmostEqual(cl.clearance(0, 0, yaw, box), brute, places=2)

    def _edge_points(self, yaw, n=400):
        cs = cl.corners(0, 0, yaw)
        for k in range(4):
            (ax, ay), (bx, by) = cs[k], cs[(k + 1) % 4]
            for i in range(n + 1):
                t = i / n
                yield ax + t * (bx - ax), ay + t * (by - ay)

    def test_circle_is_a_lower_bound(self):
        for yaw in (0, 1, 2, 3, 4, 5):
            for box in ((0.5, -1, 1, 1), (-2, -2, -1.2, 2), (0.3, 0.3, 1, 1)):
                self.assertLessEqual(cl.circle_clearance(0, 0, box), cl.clearance(0, 0, yaw, box) + 1e-9)

    def test_headings_follow_motion(self):
        s = [{"sim_t": i * 0.1, "x": i * 0.1, "y": 0.0} for i in range(5)] + \
            [{"sim_t": 0.5 + i * 0.1, "x": 0.4, "y": i * 0.1} for i in range(1, 4)]
        ys = [round(h[3], 3) for h in cl.headings(s, yaw0=2.0)]
        self.assertEqual(ys[0], 2.0)
        self.assertEqual(ys[2], 0.0)
        self.assertAlmostEqual(ys[-1], round(math.pi / 2, 3))


if __name__ == "__main__":
    unittest.main()


class SweptTests(unittest.TestCase):
    def test_stop_sweeps_from_start_yaw_to_motion_heading(self):
        """Item 6: at a stop the yaw is swept along the shorter arc (start yaw 0 -> heading +90 deg)."""
        s = [{"sim_t": 0, "x": 0, "y": 0}, {"sim_t": 1, "x": 0, "y": 0.01}, {"sim_t": 2, "x": 0, "y": 0.5}]
        yaws = [p[3] for p in cl.swept_poses(s, 0.0, math.pi / 2)]
        self.assertAlmostEqual(yaws[0], 0.0)
        self.assertTrue(any(abs(y - math.pi / 4) < 0.07 for y in yaws))
        self.assertAlmostEqual(yaws[-1], math.pi / 2)


class SamplerYawTests(unittest.TestCase):
    def test_samples_carry_true_yaw(self):
        """Item 6 (2026-12-14 round 3): samples log the true yaw for the clearance measure (log only).
        run_m1 needs rclpy, so the Sampler source is checked."""
        src = (ROOT / "experiments/nav2_agent/run_m1.py").read_text()
        body = src[src.index("class Sampler"):src.index("def running_params")]
        self.assertIn('"yaw": g.get("yaw")', body)
