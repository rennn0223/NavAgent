"""v2.4 ablation night 1 (round 16, user approval 2026-12-16): stage flags, per-run check, run script, supervisor."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "night"))
import check_v24 as C  # noqa: E402
from navagent.agent import SYSTEM, SYSTEM_M1N, TOOLSET_VERSION  # noqa: E402


def fake_run(tmp, stage, part="nk", n=None, status="DONE", note=None, seq=True, **over):
    mem, ts, sort, retry, unstick, poll, strat, ref = C.STAGES[stage]
    agent = {"strategy": strat, "toolset": ts, "version": TOOLSET_VERSION[ts],
             "prompt_sha256": hashlib.sha256((SYSTEM_M1N if ts == "m1n" else SYSTEM).encode()).hexdigest(),
             "llm": {"model": "Qwen/Qwen4-35B-A3B-FP8", "endpoint": "http://127.0.0.1:8001/v1",
                     "latency_control": {"target_s": 4.0}}}
    if not (ref == "current" and not poll):        # Agent.manifest(): absent for the defaults
        agent.update(find_ref=ref, arrival_poll=poll)
    memory = {"condition": "oracle"}
    if mem == "v2.1":
        memory["version"] = "v2.1"
    else:
        memory["score_memory"] = {"version": "v2.1"}
    m = {"agent": agent, "git_state": {"dirty": False}, "memory": memory, "reset_mode": {"mode": "converge-sim"},
         "contacts": {}, "nav2_params_running": {"fingerprint": C.FP_V18},
         "environment": {"version": "1.8", "scan_sector_deg": 360.0}}
    if sort != "ring" or retry:
        m["approach"] = {"sort": sort, "retry": retry}
    if unstick:
        m["unstick"] = {}
    m.update(over)
    if note is not None:
        m["run_note"] = note
    d = Path(tmp)
    (d / "manifest.json").write_text(json.dumps(m))
    (d / "summary.json").write_text(json.dumps({"llm_served": {}}))
    tasks = ["N1", "N3", "N4", "K1"] if part == "nk" else sorted(C.PART_TASKS[part])
    for t in tasks[: n if n is not None else len(tasks)]:
        extra = {"scoring": "answer_id"} if part == "nk" else {}
        if part in ("supp", "ctl") and t in C.SEQ_TASKS and seq:
            extra = {"scoring": "seq-1", "sequence": [{"step": 1}, {"step": 2}]}
        ev = [{"event": "start", "task": {"id": t}}, {"event": "goal"}, {"event": "unstick", "goals": []},
              {"event": "summary", "status": status, "contacts": {}, **extra}]
        (d / f"{t}_t0.jsonl").write_text("\n".join(json.dumps(e) for e in ev) + "\n")
    return d


class Stages(unittest.TestCase):
    def test_each_stage_adds_one_module(self):
        """PROPOSAL_ablation §3: every stage differs from the previous in exactly one flag; 8g parallels 8."""
        order = ["0", "1", "2", "3", "4", "5", "6", "7", "8"]
        for a, b in zip(order, order[1:]):
            diff = [i for i, (x, y) in enumerate(zip(C.STAGES[a], C.STAGES[b])) if x != y]
            self.assertEqual(len(diff), 1, (a, b, diff))
        diff = [i for i, (x, y) in enumerate(zip(C.STAGES["8"], C.STAGES["8g"])) if x != y]
        self.assertEqual(diff, [6])

    def test_round16_find_ref_committed_for_8_and_8g(self):
        self.assertEqual(C.STAGES["8"][7], "committed")
        self.assertEqual(C.STAGES["8g"][7], "committed")
        self.assertEqual(C.STAGES["7"][7], "current")

    def test_stage0_is_the_minimal_version(self):
        self.assertEqual(C.runner_args("0"), "--memory-version v1 --score-memory v2.1 --toolset m1 --approach-sort ring "
                                             "--approach-retry 0 --strategy S0 --find-ref current")
        self.assertIn("--unstick --arrival-poll", C.runner_args("8g"))


class Check(unittest.TestCase):
    def test_good_runs_pass_for_every_stage(self):
        for st in C.STAGES:
            for part in ("m1", "nk"):
                with tempfile.TemporaryDirectory() as t:
                    self.assertEqual(C.problems(fake_run(t, st, part), st, part, env={}), [], (st, part))

    def test_wrong_stage_flags_fail(self):
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "7"), "8", "nk", env={})
            self.assertTrue(any("agent" in x for x in p))
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "2"), "3", "nk", env={})
            self.assertTrue(any("approach" in x for x in p))
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "0"), "1", "nk", env={})
            self.assertTrue(any("memory v1 != v2.1" in x for x in p))

    def test_contract_error_is_an_outcome_llm_error_and_count_fail(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(C.problems(fake_run(t, "0", status="CONTRACT_ERROR"), "0", "nk", env={}), [])
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(C.problems(fake_run(t, "0", status="LLM_ERROR"), "0", "nk", env={}))
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(any("episode logs" in x for x in C.problems(fake_run(t, "3", n=2), "3", "nk", env={})))
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(C.problems(fake_run(t, "3", n=1), "3", "nk", dev=True, env={}), [])

    def test_fingerprint_and_environment(self):
        with tempfile.TemporaryDirectory() as t:
            d = fake_run(t, "5", nav2_params_running={"fingerprint": "ce917dcd"})
            self.assertTrue(any("v1.8" in x for x in C.problems(d, "5", "nk", env={})))


class Scripts(unittest.TestCase):
    def test_run_script_uses_check_args_l4_and_35b(self):
        src = (ROOT / "experiments/v2.4/night/run_v24.sh").read_text()
        self.assertIn("--target-latency 4", src)
        self.assertIn("$CHECK --args $st", src)
        self.assertNotIn("8002", src)
        self.assertIn("BASE=(0 1 2 3 4 5 6 7 8 8g)", src)

    def test_order_puts_each_stage_in_four_positions(self):
        base = ["0", "1", "2", "3", "4", "5", "6", "7", "8", "8g"]
        shifts = {1: 0, 2: 5, 3: 2, 4: 7}
        for s in base:
            pos = {(base.index(s) - k) % 10 for k in shifts.values()}
            self.assertEqual(len(pos), 4)

    def test_supervisor_v18_recovery_env(self):
        src = (ROOT / "experiments/v2.4/night/night_supervisor.sh").read_text()
        self.assertIn("RECOVERY_EXPECT_FP=" + C.FP_V18, src)
        self.assertIn("env_v1.8/check_snap.json", src)
        self.assertIn('DONE_MARK=${DONE_MARK:-V24 NIGHT$NIGHT DONE}', src)
        self.assertIn("export NIGHT=${NIGHT:-1}", src)

    def test_recovery_checks_default_unchanged_and_override(self):
        code = "import sys; sys.path.insert(0, 'experiments/v2.3'); import recovery_checks as R; print(R.EXPECT[:8], R.REF_SNAP.parent.name)"
        env = {k: v for k, v in os.environ.items() if not k.startswith("RECOVERY_")}
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout
        self.assertEqual(out.split(), ["ce917dcd", "env_v1.7"])
        env.update(RECOVERY_EXPECT_FP=C.FP_V18, RECOVERY_REF_SNAP=str(ROOT / "experiments/v2.3/env_v1.8/check_snap.json"))
        out = subprocess.run([sys.executable, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True).stdout
        self.assertEqual(out.split(), ["43d7473e", "env_v1.8"])


if __name__ == "__main__":
    unittest.main()


sys.path.insert(0, str(ROOT / "experiments" / "v2.4" / "night"))
import startup_retry as SR  # noqa: E402

TIMEOUT_LOG = ("Traceback (most recent call last):\n  File \"run_m1.py\", line 451, in main\n    nav.wait_ready(120)\n"
               "TimeoutError: not ready: map=False action=False tf=False\nterminate called without an active exception\n")
OK_INFRA = {"sim": True, "nav": True, "fingerprint": SR.EXPECT_FP, "ok": True}


class StartupRetry(unittest.TestCase):
    """Errata E2 (round 16, user decision 2026-12-16): one restart per cell, at most 3 per night, only for a
    wait_ready timeout before the first episode with simulator, Nav2 and the v1.8 fingerprint in place."""

    def cell(self, t, log=TIMEOUT_LOG, run_files=()):
        d = Path(t) / "rep1_stage3" / "m1"
        (d / "20261216T000000Z_x").mkdir(parents=True)
        (d / "run.log").write_text(log)
        for f in run_files:
            (d / "20261216T000000Z_x" / f).write_text("{}")
        return d

    def test_eligible_only_for_timeout_without_output(self):
        with tempfile.TemporaryDirectory() as t:
            self.assertTrue(SR.eligible(self.cell(t))[0])
        with tempfile.TemporaryDirectory() as t:
            self.assertFalse(SR.eligible(self.cell(t, run_files=("manifest.json",)))[0])
        with tempfile.TemporaryDirectory() as t:
            self.assertFalse(SR.eligible(self.cell(t, run_files=("K1_t0.jsonl",)))[0])
        with tempfile.TemporaryDirectory() as t:
            self.assertFalse(SR.eligible(self.cell(t, log="Traceback\nKeyError: 'x'\n"))[0])

    def test_once_per_cell_three_per_night_and_infra(self):
        with tempfile.TemporaryDirectory() as t:
            st = Path(t) / "state.json"
            d = self.cell(t)
            ok = lambda: OK_INFRA
            self.assertEqual(SR.decide(d, st, "a", ok)["decision"], "retry")
            self.assertEqual(SR.decide(d, st, "a", ok)["decision"], "stop")          # same cell again
            self.assertEqual(SR.decide(d, st, "b", ok)["decision"], "retry")
            self.assertEqual(SR.decide(d, st, "c", ok)["decision"], "retry")
            e = SR.decide(d, st, "d", ok)
            self.assertEqual((e["decision"], e["reason"]), ("stop", "night limit 3 reached"))
            self.assertEqual(json.loads(st.read_text())["total"], 3)
        with tempfile.TemporaryDirectory() as t:
            bad = dict(OK_INFRA, fingerprint="ce917dcd", ok=False)
            self.assertEqual(SR.decide(self.cell(t), Path(t) / "s.json", "a", lambda: bad)["decision"], "stop")

    def test_run_note_keeps_previous_note(self):
        ev = {"time": "T", "error": "TimeoutError: not ready:", "retry_no": 1, "infra": OK_INFRA}
        n = json.loads(SR.run_note(ev, json.dumps({"recovery": 1})))
        self.assertEqual(n["recovery"], 1)
        self.assertEqual(n["startup_retry"]["retry_no"], 1)

    def test_run_script_retries_once_then_continues(self):
        """run_v24.sh with a fake runner: first call times out at startup, second call writes a good run."""
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            fake = t / "fake_runner.py"
            fake.write_text(
                "import sys, os, json\nfrom pathlib import Path\n"
                f"sys.path.insert(0, {str(ROOT)!r})\n"
                "from tests.test_v24_night import fake_run\n"
                "out = Path(sys.argv[sys.argv.index('--out') + 1])\n"
                "mark = out.parent.parent.parent / 'called'\n"
                "if not mark.exists():\n"
                "    mark.write_text('1'); print('TimeoutError: not ready: map=False action=False tf=False'); sys.exit(134)\n"
                "run = out / 'r1'; run.mkdir(parents=True)\n"
                "n = os.environ.get('NAVAGENT_RUN_NOTE')\n"
                "fake_run(run, '3', out.name, note=json.loads(n) if n else None)\n")
            env = dict(os.environ, NO_ROS="1", RUNNER=str(fake), REPS="1", STAGES_ONLY="3", DEV="1",
                       LOCK=str(t / "lock.json"), STARTUP_RETRY_INFRA_JSON=json.dumps(OK_INFRA),
                       EXPECT_FP=C.FP_V18, M1_ONLY="sofa-behind")
            env.pop("NAVAGENT_RUN_NOTE", None)
            # nk part: the fake runner's marker already exists, so it succeeds at once
            r = subprocess.run(["bash", str(ROOT / "experiments/v2.4/night/run_v24.sh"), str(t / "io"), str(t / "out")],
                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
            self.assertIn("V24 NIGHT1 DONE", r.stdout, r.stdout + r.stderr)
            self.assertIn("STARTUP_RETRY", r.stdout)
            self.assertEqual(json.loads((t / "out/startup_retries.json").read_text())["total"], 1)
            self.assertTrue(list((t / "out/rep1_stage3").glob("m1_startup_failed_*")))
            m = json.loads((t / "out/rep1_stage3/m1/r1/manifest.json").read_text())
            self.assertEqual(m["run_note"]["startup_retry"]["retry_no"], 1)
            nk = json.loads(next((t / "out/rep1_stage3/nk").glob("*/manifest.json")).read_text())
            self.assertNotIn("run_note", nk)            # the note belongs to the retried cell only


class Nights23(unittest.TestCase):
    """Round 17 (user approval 2026-12-17): night 2 = anchor A + 7 leave-one-out groups on the 9 tasks x 4;
    night 3 = night-2 groups + stage 0 on tasks_supp_v24.json x 3 plus the old-rule control Ainstr (M1, M3)
    (PROPOSAL_ablation.md §3, PREDICTIONS_v24.md night 2 / night 3)."""
    GROUPS = {"xfloor": (0, "v1"), "xnear": (1, "m1"), "xP2": (2, "ring"), "xretry": (3, 0), "xunstick": (4, False),
              "xpoll": (5, False), "xref": (7, "current")}

    def test_anchor_is_8g_and_each_group_drops_one_module(self):
        self.assertEqual(C.STAGES["A"], C.STAGES["8g"])
        for g, (i, v) in self.GROUPS.items():
            diff = [k for k, (x, y) in enumerate(zip(C.STAGES["A"], C.STAGES[g])) if x != y]
            self.assertEqual(diff, [i], g)
            self.assertEqual(C.STAGES[g][i], v, g)

    def test_control_is_anchor_with_find_ref_instruction(self):
        diff = [k for k, (x, y) in enumerate(zip(C.STAGES["A"], C.STAGES["Ainstr"])) if x != y]
        self.assertEqual(diff, [7])
        self.assertEqual(C.STAGES["Ainstr"][7], "instruction")
        self.assertIn("--find-ref instruction", C.runner_args("Ainstr"))

    def test_supp_and_ctl_parts(self):
        for g in ("A", "xfloor", "0"):
            with tempfile.TemporaryDirectory() as t:
                self.assertEqual(C.problems(fake_run(t, g, "supp"), g, "supp", env={}), [], g)
        with tempfile.TemporaryDirectory() as t:
            self.assertEqual(C.problems(fake_run(t, "Ainstr", "ctl"), "Ainstr", "ctl", env={}), [])
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "A", "supp", seq=False), "A", "supp", env={})
            self.assertTrue(any("sequence scoring" in x for x in p), p)
        with tempfile.TemporaryDirectory() as t:
            p = C.problems(fake_run(t, "A", "supp"), "A", "ctl", env={})
            self.assertTrue(any("not in part ctl" in x for x in p) and any("episode logs" in x for x in p), p)

    def _night(self, night):
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            fake = t / "fake_runner.py"
            fake.write_text(
                "import sys, re\nfrom pathlib import Path\n"
                f"sys.path.insert(0, {str(ROOT)!r})\n"
                "from tests.test_v24_night import fake_run\n"
                "out = Path(sys.argv[sys.argv.index('--out') + 1])\n"
                "g = re.match(r'rep\\d+_stage(\\w+)', out.parent.name).group(1)\n"
                "run = out / 'r1'; run.mkdir(parents=True)\n"
                "fake_run(run, g, out.name)\n"
                "print(' '.join(sys.argv[1:]))\n")
            env = dict(os.environ, NO_ROS="1", RUNNER=str(fake), NIGHT=str(night), LOCK=str(t / "lock.json"),
                       EXPECT_FP=C.FP_V18)
            env.pop("NAVAGENT_RUN_NOTE", None)
            r = subprocess.run(["bash", str(ROOT / "experiments/v2.4/night/run_v24.sh"), str(t / "io"), str(t / "out")],
                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)
            self.assertIn(f"V24 NIGHT{night} DONE", r.stdout, r.stdout + r.stderr)
            cells = sorted(str(p.relative_to(t / "out")) for p in (t / "out").glob("rep*_stage*/*"))
            logs = {c: (t / "out" / c / "run.log").read_text() for c in cells}
            return cells, logs

    def test_night2_cells(self):
        cells, logs = self._night(2)
        groups = ["A", "xfloor", "xnear", "xP2", "xretry", "xunstick", "xpoll", "xref"]
        self.assertEqual(cells, sorted(f"rep{r}_stage{g}/{p}" for r in (1, 2, 3, 4) for g in groups for p in ("m1", "nk")))
        self.assertIn("tasks_nk.json", logs["rep1_stageA/nk"])
        self.assertIn("--find-ref current", logs["rep2_stagexref/m1"])

    def test_night3_cells(self):
        cells, logs = self._night(3)
        groups = ["A", "xfloor", "xnear", "xP2", "xretry", "xunstick", "xpoll", "xref", "0"]
        want = [f"rep{r}_stage{g}/supp" for r in (1, 2, 3) for g in groups] + [f"rep{r}_stageAinstr/ctl" for r in (1, 2, 3)]
        self.assertEqual(cells, sorted(want))
        self.assertIn("tasks_supp_v24.json", logs["rep1_stage0/supp"])
        self.assertNotIn("--only", logs["rep1_stage0/supp"])
        self.assertIn("--only M1,M3", logs["rep3_stageAinstr/ctl"])
        self.assertIn("--find-ref instruction", logs["rep3_stageAinstr/ctl"])

    def test_night3_order_positions(self):
        base = ["A", "xfloor", "xnear", "xP2", "xretry", "xunstick", "xpoll", "xref", "0", "Ainstr"]
        for s in base:
            self.assertEqual(len({(base.index(s) - k) % 10 for k in (0, 3, 6)}), 3)


class Chain(unittest.TestCase):
    """Round 17 (user decision 2026-12-17): night 3 runs only if night 2 ended normally and used fewer than two
    automatic recoveries; every night starts with its dev checks, a failing dev check stops."""

    def _chain(self, plan):
        # plan: state-dir name -> (exit code, recoveries)
        with tempfile.TemporaryDirectory() as t:
            t = Path(t)
            fake = t / "fake_sup.sh"
            fake.write_text("#!/bin/bash\nst=$3; mkdir -p $st; n=$(basename $st)\n"
                            "echo \"$n NIGHT=$NIGHT DEV=${DEV:-0} MAX_RECOV=${MAX_RECOV:-x} SUPP_ONLY=${SUPP_ONLY:-}\" >> $(dirname $st)/calls\n"
                            + "".join(f"[ $n = {k} ] && {{ for i in $(seq 1 {r}); do touch $st/recovery_$i.json; done; exit {c}; }}\n"
                                      for k, (c, r) in plan.items()) + "exit 0\n")
            fake.chmod(0o755)
            env = dict(os.environ, SUP=str(fake), RUNS=str(t / "runs"))
            r = subprocess.run(["bash", str(ROOT / "experiments/v2.4/night/chain_n23.sh"), "io", str(t / "st"), "E2", "E3"],
                               cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
            calls = (t / "st/calls").read_text().splitlines() if (t / "st/calls").exists() else []
            return r.returncode, calls

    def test_all_good_runs_four_supervisors(self):
        rc, calls = self._chain({})
        self.assertEqual(rc, 0)
        self.assertEqual([c.split()[0] for c in calls], ["dev2", "night2", "dev3", "night3"])
        self.assertIn("NIGHT=3 DEV=1", calls[2])
        self.assertIn("SUPP_ONLY=M1,F5", calls[2])
        self.assertIn("MAX_RECOV=2", calls[1])

    def test_night3_skipped_after_a_stop_or_two_recoveries(self):
        rc, calls = self._chain({"night2": (2, 0)})
        self.assertEqual((rc, [c.split()[0] for c in calls]), (3, ["dev2", "night2"]))
        rc, calls = self._chain({"night2": (0, 2)})
        self.assertEqual((rc, [c.split()[0] for c in calls]), (3, ["dev2", "night2"]))
        rc, calls = self._chain({"dev2": (0, 1), "night2": (0, 1)})
        self.assertEqual(rc, 3)
        self.assertIn("MAX_RECOV=1", calls[1])
        rc, calls = self._chain({"night2": (0, 1)})
        self.assertEqual([c.split()[0] for c in calls], ["dev2", "night2", "dev3", "night3"])

    def test_failing_dev_check_stops(self):
        rc, calls = self._chain({"dev2": (2, 0)})
        self.assertEqual((rc, len(calls)), (2, 1))
        rc, calls = self._chain({"dev3": (2, 0)})
        self.assertEqual((rc, [c.split()[0] for c in calls]), (2, ["dev2", "night2", "dev3"]))


import nav2_watch as NW  # noqa: E402


class Liveness(unittest.TestCase):
    """Errata E3 (round 16, user decision 2026-12-16): Nav2 alive = process + /carter1/map publisher + parameters
    readable; two failing checks 15 s apart = stalled; at most two recoveries a night."""

    def test_judge(self):
        ok = {n: True for n in NW.NODES}
        self.assertTrue(NW.judge(1, ok))
        self.assertFalse(NW.judge(0, ok))
        self.assertFalse(NW.judge(1, dict(ok, amcl=False)))
        self.assertFalse(NW.judge(1, {}))

    def test_status_fresh_stale_missing(self):
        with tempfile.TemporaryDirectory() as t:
            f = Path(t) / "w.jsonl"
            self.assertEqual(NW.status(f), 2)
            f.write_text(json.dumps({"t": "2026-12-16T10:00:00Z", "ok": True}) + "\n")
            t0 = 1797415200.0                       # 2026-12-16T10:00:00Z
            self.assertEqual(NW.status(f, 40, now=t0 + 10), 0)
            self.assertEqual(NW.status(f, 40, now=t0 + 60), 2)
            with f.open("a") as h:
                h.write(json.dumps({"t": "2026-12-16T10:00:15Z", "ok": False}) + "\n")
            self.assertEqual(NW.status(f, 40, now=t0 + 20), 1)

    def test_supervisor_rules(self):
        src = (ROOT / "experiments/v2.4/night/night_supervisor.sh").read_text()
        self.assertIn('cd "$(dirname "$0")/../../.."', src)          # repo root from experiments/v2.4/night
        self.assertIn("MAX_RECOV=${MAX_RECOV:-2}", src)
        self.assertIn("nav2_watch.py status", src)
        self.assertIn("save_stall_evidence", src)
        self.assertIn("liveness_events.jsonl", src)
        loop = src.split("while kill -0 $CH")[1].split("done")[0]
        self.assertEqual(loop.count("nav_up"), 2)                  # two checks 15 s apart
        self.assertIn("sleep 15", loop)
        for rel in ("experiments/v2.4/night/run_v24.sh", "experiments/v2.3/recovery_checks.py",
                    "experiments/v2.3/formal_cleanup.sh", "experiments/v2.4/night/nav2_watch.py",
                    "experiments/v2.3/env_v1.8/check_snap.json"):
            self.assertTrue((ROOT / rel).exists(), rel)
