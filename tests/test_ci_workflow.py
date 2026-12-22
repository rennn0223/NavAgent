"""The CI workflow file must be valid YAML (maintenance round, 2026-12-22).

Regression: the first Actions run of branch maintenance failed in 0 s with "workflow file issue" because a step
name held an unquoted ": " (`- name: ruff check (ruff.toml: E9 ...)`), which YAML reads as a nested mapping.
The stdlib check below catches that class of mistake without PyYAML; a full parse runs when PyYAML is installed.
"""
import pathlib
import re
import unittest

WORKFLOW = pathlib.Path(__file__).resolve().parent.parent / ".github" / "workflows" / "ci.yml"
KEY_VALUE = re.compile(r"^\s*(?:- )?[A-Za-z_][\w-]*: (?P<value>.+)$")

try:
    import yaml
except ImportError:
    yaml = None


def unquoted_colon_values(text: str) -> list[tuple[int, str]]:
    """Lines whose plain (unquoted) scalar value contains ': ' or ends with ':'."""
    bad = []
    in_block = None
    for n, line in enumerate(text.splitlines(), 1):
        indent = len(line) - len(line.lstrip())
        if in_block is not None:
            if line.strip() and indent <= in_block:
                in_block = None
            else:
                continue
        if line.lstrip().startswith("#"):
            continue
        m = KEY_VALUE.match(line)
        if not m:
            continue
        value = m.group("value").strip()
        if value in ("|", ">", "|-", ">-"):
            in_block = indent
            continue
        if value[0] in "\"'{[" or value.startswith("${{"):
            continue
        value = value.split(" #", 1)[0]
        if ": " in value or value.endswith(":"):
            bad.append((n, line.strip()))
    return bad


class TestCIWorkflow(unittest.TestCase):
    def test_no_unquoted_colon_in_plain_values(self):
        self.assertEqual(unquoted_colon_values(WORKFLOW.read_text(encoding="utf-8")), [])

    def test_checker_catches_the_original_mistake(self):
        text = "steps:\n  - name: ruff check (ruff.toml: E9 and F only)\n    run: ruff check .\n"
        self.assertEqual([n for n, _ in unquoted_colon_values(text)], [2])

    def test_checker_ignores_quoted_values_and_run_blocks(self):
        text = ('  - name: "ruff check (ruff.toml: E9)"\n'
                "    run: |\n"
                "      echo a: b\n"
                "  - name: plain\n")
        self.assertEqual(unquoted_colon_values(text), [])

    def test_ci_installs_pyyaml_so_the_parse_test_runs_there(self):
        """maintenance round 2: on Actions the parse test below was skipped (no PyYAML); CI now installs it."""
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertRegex(text, r"pip install [^\n]*\bpyyaml\b")
        self.assertIn("pytest -q -rs", text)

    @unittest.skipIf(yaml is None, "PyYAML not installed; the stdlib check above still runs")
    def test_parses_as_yaml_with_three_jobs(self):
        data = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        self.assertEqual(sorted(data["jobs"]), ["ruff", "shellcheck", "tests"])


if __name__ == "__main__":
    unittest.main()
