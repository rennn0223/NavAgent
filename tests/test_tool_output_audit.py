"""Tool output audit (branch maintenance, user request 2026-12-22 item 1): docs/TOOL_OUTPUT_AUDIT.md lists every field
the tools return to the LLM. This test runs the same instruction on the mock backend with the car still and with the
car moved first, and with S0 against S1 / S1g, then compares the tool results field by field against the table.

It fails when a tool returns a field the table does not list, or when a field the table calls 相同 (same) differs, or
one it calls 不同 (different) comes out the same. A new field that depends on the robot's position therefore fails
here until the table is updated. Documentation and test only: no behaviour change. Mock navigation and a scripted
model only (CLAUDE.md: unit tests use fakes)."""
from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

from navagent.agent import Agent
from navagent.mock import MockNav, demo_memory, demo_validator

DOC = Path(__file__).resolve().parents[1] / "docs" / "TOOL_OUTPUT_AUDIT.md"
INSTRUCTION = "去沙發"
MOVED_TO = (13.0, 4.0)
FIND_REFS = ("current", "instruction", "committed")
TOOLSETS = ("m1", "m1n", "m3")
# Same keys as the thesis explorer (experiments/nav2_agent/run_m3.py, M3Runner.explore), fixed values.
EXPLORE_RESULT = {"drive": "succeeded", "new_objects": {}, "explored_frac": 0.5, "explored_gain": 0.1}
COLUMNS = {"moved": {"current": 4, "instruction": 5, "committed": 6},
           "s1": {"current": 7, "instruction": 8, "committed": 9}}


class MovableNav(MockNav):
    """MockNav that can be put somewhere else while no goal is active ("the car moved first")."""

    def shift(self, x: float, y: float) -> None:
        self.wait_result(5.0)
        with self._lock:
            self._update()
            if self._state == "active":
                raise AssertionError("shift while a goal is active")
            self._x, self._y = x, y


class ScriptLLM:
    """Replies from a script. With ``move`` the car is shifted during the first call, after the agent has read the
    instruction pose and before any tool runs."""

    def __init__(self, script, nav: MovableNav, move=None):
        self.script, self.nav, self.move, self.n = list(script), nav, move, 0

    def chat(self, messages):
        self.n += 1
        if self.n == 1 and self.move:
            self.nav.shift(*self.move)
        if not self.script:
            return json.dumps({"tool": "give_up", "args": {"reason": "script ended"}, "note": "t"}), {}
        return json.dumps(self.script.pop(0)), {"latency_s": 0.0}

    def manifest(self):
        return {"fake": True}


def c(tool, **args):
    return {"tool": tool, "args": args, "note": "t"}


def script_position(toolset: str) -> list:
    """S0, still against moved: a premature done (NOT_THERE), then the normal drive."""
    s = [c("find", label="sofa"), c("find", label="chair"), c("done", id="sofa_lobby"), c("verify", id="shelf_books"),
         c("go_to", id="sofa_lobby"), c("wait"), c("verify", id="sofa_lobby"), c("done", id="sofa_lobby")]
    return [x for x in s if toolset == "m3" or x["tool"] != "verify"]


def script_s1(toolset: str) -> list:
    """S0 against S1 / S1g (car still): find, go_to the speculated sofa, wait, done."""
    s = [c("find", label="sofa"), c("find", label="chair"), c("go_to", id="sofa_lobby"), c("wait"),
         c("verify", id="sofa_lobby"), c("done", id="sofa_lobby")]
    return [x for x in s if toolset == "m3" or x["tool"] != "verify"]


def script_fixed(toolset: str) -> list:
    """Errors and relations: same in every condition."""
    s = [c("wait"), c("find", label="unicorn"), c("go_to", id="no_such_id"), c("done", id="no_such_id"),
         c("find", label="plant", near="sofa"), c("find", label="plant", near="sofa_lobby"),
         c("find", label="plant", near="no_such_thing"), c("find", label="shelf", near="sofa"),
         c("verify", id="no_such_id"), c("explore"), c("give_up", reason="t")]
    return [x for x in s if toolset == "m3" or x["tool"] not in ("verify", "explore")]


def run(script, toolset, find_ref, strategy, move=None) -> list:
    nav = MovableNav(speed=1e6)
    kw = {}
    if toolset == "m3":
        kw = dict(looker=lambda o: True, explorer=lambda: dict(EXPLORE_RESULT))
    ag = Agent(ScriptLLM(script, nav, move), demo_memory(), demo_validator(), nav, toolset=toolset,
               find_ref=find_ref, strategy=strategy, **kw)
    out = []
    inner = ag.execute

    def execute(call):
        res = inner(call)
        out.append((call["tool"], json.loads(json.dumps(res))))
        return res

    ag.execute = execute
    ag.run(INSTRUCTION)
    return out


def flatten(tool: str, res: dict) -> dict:
    """{field name as in the table: comparable value}. find objects are compared by id: order as one field, the
    other fields per id. distance_from_<name>_m is reported under that generic name."""
    flat = {}
    for k, v in res.items():
        if tool == "find" and k == "objects":
            flat["objects[].id"] = [o["id"] for o in v]
            for o in v:
                for ok, ov in o.items():
                    if ok == "id":
                        continue
                    name = "objects[]." + ("distance_from_<ref>_m" if ok.startswith("distance_from_") else ok)
                    flat.setdefault(name, {})[o["id"]] = ov
        else:
            flat[k] = v
    return flat


def compare(a: list, b: list) -> dict:
    """{(tool, field): "相同" | "不同"} over the steps of two runs (a field missing on one side counts as 不同)."""
    if [t for t, _ in a] != [t for t, _ in b]:
        raise AssertionError(f"tool sequences differ: {[t for t, _ in a]} / {[t for t, _ in b]}")
    seen: dict = {}
    for (tool, ra), (_, rb) in zip(a, b):
        fa, fb = flatten(tool, ra), flatten(tool, rb)
        for k in set(fa) | set(fb):
            same = k in fa and k in fb and fa[k] == fb[k]
            key = (tool, k)
            seen[key] = "不同" if (not same or seen.get(key) == "不同") else "相同"
    return seen


def load_table() -> dict:
    """{(tool, field): [cells]} from the table between the audit-table markers."""
    text = DOC.read_text(encoding="utf-8")
    m = re.search(r"<!-- audit-table:start -->(.*?)<!-- audit-table:end -->", text, re.S)
    if not m:
        raise AssertionError("audit table markers missing in " + str(DOC))
    rows = {}
    for line in m.group(1).splitlines():
        cells = [x.strip() for x in line.strip().strip("|").split("|")]
        if len(cells) < 10 or cells[0] in ("工具", "") or set(cells[0]) <= set("-: "):
            continue
        key = (cells[0], cells[1].strip("`"))
        if key in rows:
            raise AssertionError(f"duplicate row {key}")
        rows[key] = cells
    return rows


class ToolOutputAudit(unittest.TestCase):
    """Item 1 of the maintenance round: the field table and the tool results agree."""

    @classmethod
    def setUpClass(cls):
        cls.table = load_table()
        cls.observed: dict = {}
        cls.fields: set = set()
        for ts in TOOLSETS:
            for fr in FIND_REFS:
                for make in (script_position, script_fixed):
                    a = run(make(ts), ts, fr, "S0")
                    b = run(make(ts), ts, fr, "S0", MOVED_TO)
                    cls._record("moved", fr, ts, make.__name__, compare(a, b), a + b)
                for strategy in ("S1", "S1g"):
                    for make in (script_s1, script_fixed):
                        a = run(make(ts), ts, fr, "S0")
                        b = run(make(ts), ts, fr, strategy)
                        cls._record("s1", fr, ts, f"{make.__name__}/{strategy}", compare(a, b), a + b)

    @classmethod
    def _record(cls, kind, find_ref, toolset, label, result, runs):
        for tool, res in runs:
            cls.fields |= {(tool, k) for k in flatten(tool, res)}
        for key, verdict in result.items():
            cls.observed.setdefault((kind, find_ref, key), []).append((verdict, toolset, label))

    def test_every_returned_field_is_in_the_table(self):
        missing = sorted(self.fields - set(self.table))
        self.assertEqual(missing, [], "fields returned by a tool but not listed in docs/TOOL_OUTPUT_AUDIT.md")

    def test_comparisons_match_the_table(self):
        wrong = []
        for (kind, fr, key), hits in sorted(self.observed.items()):
            row = self.table.get(key)
            if row is None:
                continue
            want = row[COLUMNS[kind][fr]]
            got = "不同" if any(v == "不同" for v, _, _ in hits) else "相同"
            if want != got:
                wrong.append(f"{key} {kind} find_ref={fr}: table {want!r}, observed {got!r} {hits}")
        self.assertEqual(wrong, [])

    def test_untested_cells_are_really_untested(self):
        """A cell marked — must not be observed; a cell marked 相同 / 不同 must be."""
        wrong = []
        for key, row in self.table.items():
            for kind, cols in COLUMNS.items():
                for fr, i in cols.items():
                    hit = (kind, fr, key) in self.observed
                    if row[i] == "—" and hit:
                        wrong.append(f"{key} {kind} {fr}: marked — but observed")
                    if row[i] in ("相同", "不同") and not hit:
                        wrong.append(f"{key} {kind} {fr}: marked {row[i]} but not observed")
                    if row[i] not in ("相同", "不同", "—"):
                        wrong.append(f"{key} {kind} {fr}: unknown cell {row[i]!r}")
        self.assertEqual(wrong, [])

    def test_position_independent_rows_never_differ(self):
        """隨目前位置 = 否 rows must be 相同 (or —) in every moved and S1 column."""
        wrong = [key for key, row in self.table.items()
                 if row[2] == "否" and any(row[i] == "不同" for cols in COLUMNS.values() for i in cols.values())]
        self.assertEqual(wrong, [])

    def test_known_position_fields_are_listed_as_position_dependent(self):
        """The four fields the user named: go_to distance_m, wait distance_to_target_m, done and verify distance_m."""
        for key in [("go_to", "distance_m"), ("wait", "distance_to_target_m"), ("done", "distance_m"),
                    ("verify", "distance_m"), ("find", "objects[].distance_m")]:
            with self.subTest(key=key):
                self.assertEqual(self.table[key][2], "是")

    def test_table_detects_a_new_position_field(self):
        """Regression guard for the guard: a result with an extra field the table lacks is reported."""
        extra = flatten("go_to", {"status": "driving", "to": "x", "distance_m": 1.0, "eta_s": 3.0})
        self.assertIn(("go_to", "eta_s"), {("go_to", k) for k in extra} - set(self.table))


if __name__ == "__main__":
    unittest.main()
