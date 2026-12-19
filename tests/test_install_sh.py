"""install.sh (branch ui-chat, user request 2026-12-20 part 3): plan, dry run and refusals, without installing.
Runs bash locally with a temporary HOME; nothing is downloaded."""
from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.sh"


@unittest.skipIf(shutil.which("bash") is None, "bash not available")
class TestInstallScript(unittest.TestCase):
    def run_sh(self, *args, home=None):
        home = home or self.home
        env = {"HOME": home, "PATH": "/usr/bin:/bin"}
        return subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def test_dry_run_lists_plan_and_changes_nothing(self):
        p = self.run_sh("--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("create virtual environment", p.stdout)
        self.assertIn(".local/share/navagent/venv", p.stdout)
        self.assertIn("archive/refs/tags/navagent-2.5.0.tar.gz", p.stdout)
        self.assertIn("Not done: sudo, system packages, model weights, starting services, usage data.", p.stdout)
        self.assertIn("(dry run: nothing changed)", p.stdout)
        self.assertEqual(os.listdir(self.home), [])

    def test_prefix_and_bin_dir(self):
        p = self.run_sh("--dry-run", "--prefix", self.home + "/x", "--bin-dir", self.home + "/b")
        self.assertIn(self.home + "/x/venv", p.stdout)
        self.assertIn(self.home + "/b/navagent-chat", p.stdout)

    def test_uninstall_dry_run_and_foreign_link_kept(self):
        b = Path(self.home) / ".local" / "bin"
        b.mkdir(parents=True)
        (b / "navagent-chat").symlink_to("/usr/bin/true")
        p = self.run_sh("--uninstall")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("left", p.stdout)
        self.assertTrue((b / "navagent-chat").is_symlink())

    def test_unknown_option_fails(self):
        p = self.run_sh("--bogus")
        self.assertEqual(p.returncode, 1)
        self.assertIn("unknown option", p.stderr)

    def test_no_sudo_in_script(self):
        text = SCRIPT.read_text()
        self.assertNotIn("sudo ", text.replace("no sudo", "").replace("with sudo", "").replace("sudo,", ""))
        self.assertIn('NAVAGENT_REF="navagent-2.5.0"', text)


if __name__ == "__main__":
    unittest.main()
