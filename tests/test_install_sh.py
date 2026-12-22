"""install.sh (branch ui-chat, user request 2026-12-20 part 3): plan, dry run and refusals, without installing.
Runs bash locally with a temporary HOME; nothing is downloaded."""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "install.sh"
# install.sh refuses to run as root (it installs into the user's home; that refusal is intended and checked by
# TestRootRefusal). Run as root, every test that executes the script would only see that refusal, so those classes are
# skipped there (maintenance round item 3, 2026-12-22; e.g. a container that runs the tests as root).
IS_ROOT = hasattr(os, "geteuid") and os.geteuid() == 0
ROOT_REASON = "running as root: install.sh refuses root by design (see TestRootRefusal)"


@unittest.skipIf(shutil.which("bash") is None, "bash not available")
@unittest.skipIf(IS_ROOT, ROOT_REASON)
class TestInstallScript(unittest.TestCase):
    def run_sh(self, *args, home=None, path_prefix=None):
        home = home or self.home
        env = {"HOME": home, "PATH": (path_prefix + ":" if path_prefix else "") + "/usr/bin:/bin"}
        return subprocess.run(["bash", str(SCRIPT), *args], env=env, capture_output=True, text=True, timeout=60)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = self.tmp.name

    def tearDown(self):
        self.tmp.cleanup()

    def fake_linux_host(self):
        """A fake `uname` (Linux) and a fake python3 (3.12) outside HOME, so the result does not depend on the host:
        macOS's /usr/bin/python3 is 3.9.6 (first Actions run on macos-latest, maintenance round 2)."""
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        fake = Path(d.name)
        (fake / "uname").write_text("#!/bin/sh\necho Linux\n")
        (fake / "python3").write_text(FAKE_PY)
        for f in ("uname", "python3"):
            (fake / f).chmod(0o755)
        return str(fake)

    def test_dry_run_lists_plan_and_changes_nothing(self):
        p = self.run_sh("--dry-run", path_prefix=self.fake_linux_host())
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("create virtual environment", p.stdout)
        self.assertIn(".local/share/navagent/venv", p.stdout)
        self.assertIn("archive/refs/tags/navagent-2.5.3.tar.gz", p.stdout)
        self.assertIn("Not done: sudo, system packages, model weights, starting services, usage data.", p.stdout)
        self.assertIn("(dry run: nothing changed)", p.stdout)
        self.assertEqual(os.listdir(self.home), [])

    def test_prefix_and_bin_dir(self):
        p = self.run_sh("--dry-run", "--prefix", self.home + "/x", "--bin-dir", self.home + "/b",
                        path_prefix=self.fake_linux_host())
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

    def test_uninstall_keeps_a_venv_we_did_not_install(self):
        """--prefix points at a place that holds a 'venv' folder this script did not create (no marker file):
        --uninstall must not delete it, must say why, and must leave the links alone (user request round 2, 1.1)."""
        prefix = Path(self.home) / "someone_else"
        venv = prefix / "venv"
        (venv / "bin").mkdir(parents=True)
        (venv / "important.txt").write_text("keep me")
        b = Path(self.home) / "bin"
        b.mkdir()
        (b / "navagent-chat").symlink_to(venv / "bin" / "navagent-chat")
        p = self.run_sh("--uninstall", "--prefix", str(prefix), "--bin-dir", str(b))
        self.assertEqual(p.returncode, 1)
        self.assertIn("has no .navagent-install-sh file, so this script did not install it", p.stdout)
        self.assertEqual((venv / "important.txt").read_text(), "keep me")
        self.assertTrue((b / "navagent-chat").is_symlink())

    def test_uninstall_removes_a_marked_venv(self):
        prefix = Path(self.home) / "mine"
        venv = prefix / "venv"
        (venv / "bin").mkdir(parents=True)
        (venv / ".navagent-install-sh").write_text("installed by NavAgent install.sh\n")
        b = Path(self.home) / "bin"
        b.mkdir()
        for c in ("navagent-chat", "navagent-doctor"):
            (b / c).symlink_to(venv / "bin" / c)
        p = self.run_sh("--uninstall", "--prefix", str(prefix), "--bin-dir", str(b))
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertFalse(venv.exists())
        self.assertEqual(list(b.iterdir()), [])

    def test_unknown_option_fails(self):
        p = self.run_sh("--bogus")
        self.assertEqual(p.returncode, 1)
        self.assertIn("unknown option", p.stderr)

    def test_no_sudo_in_script(self):
        text = SCRIPT.read_text()
        self.assertNotIn("sudo ", text.replace("no sudo", "").replace("with sudo", "").replace("sudo,", ""))
        self.assertIn('NAVAGENT_REF="navagent-2.5.3"', text)


TOOLS = ("uname", "id", "cat", "readlink", "rm", "mkdir", "rmdir", "touch", "ln", "sed", "head")


@unittest.skipIf(shutil.which("bash") is None, "bash not available")
@unittest.skipIf(IS_ROOT, ROOT_REASON)
class TestFindPython(unittest.TestCase):
    """Which Python install.sh uses (branch ui-chat, user request 2026-12-20 round 4): an old python3, uv, --python,
    --no-uv. The PATH holds only the tools the script needs plus fakes; nothing is downloaded and uv's install
    subcommand must never be called in these dry runs."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.home.mkdir()
        self.tools = root / "tools"
        self.tools.mkdir()
        for t in TOOLS:
            found = shutil.which(t)
            if found:
                (self.tools / t).symlink_to(found)
        self.fake = root / "fake"
        self.fake.mkdir()
        self.uv_log = root / "uv.log"
        self.real_python = os.path.realpath(sys.executable)

    def tearDown(self):
        self.tmp.cleanup()

    def write_exe(self, name, body):
        f = self.fake / name
        f.write_text("#!/bin/sh\n" + body)
        f.chmod(0o755)
        return f

    def old_python3(self, name="python3"):
        return self.write_exe(name, 'echo "3.9.6 0"\n')

    def fake_uv(self, finds=None):
        found = f'echo "{finds}"; exit 0' if finds else 'echo "error: No interpreter found" >&2; exit 2'
        self.write_exe("uv", f'''echo "$*" >> "{self.uv_log}"
[ "$1" = "--no-cache" ] || {{ echo "uv called without --no-cache" >&2; exit 3; }}
shift
case "$1 $2" in
    "python find") {found} ;;
    "python dir") echo /fake-uv-home/python ;;
    "python install") exit 0 ;;
    *) exit 2 ;;
esac
''')

    def uv_calls(self):
        return self.uv_log.read_text().splitlines() if self.uv_log.exists() else []

    def run_sh(self, *args):
        env = {"HOME": str(self.home), "PATH": f"{self.fake}:{self.tools}"}
        return subprocess.run([shutil.which("bash"), str(SCRIPT), *args], env=env, capture_output=True, text=True,
                              timeout=60)

    def test_old_python3_and_no_uv_explains_both_ways_and_exits_1(self):
        old = self.old_python3()
        (self.tools / "uname").unlink()
        self.write_exe("uname", "echo Linux\n")
        p = self.run_sh("--dry-run")
        self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
        self.assertIn(f"python3 is {old} (Python 3.9.6), which is older than 3.10.", p.stderr)
        self.assertIn("uv: not on PATH.", p.stderr)
        self.assertIn("a. install uv, then run this script again", p.stderr)
        self.assertIn("curl -LsSf https://astral.sh/uv/install.sh | sh", p.stderr)
        self.assertNotIn("brew install uv", p.stderr)
        self.assertIn("b. install Python 3.10 or newer yourself and name it:", p.stderr)
        self.assertIn("bash install.sh --python /path/to/python3.12", p.stderr)
        self.assertIn("This script does not install uv or Python for you.", p.stderr)
        self.assertEqual(p.stdout, "")
        self.assertEqual(os.listdir(self.home), [])

    def test_macos_message_offers_brew_and_the_official_installer(self):
        self.old_python3()
        (self.tools / "uname").unlink()
        self.write_exe("uname", "echo Darwin\n")
        p = self.run_sh("--dry-run")
        self.assertEqual(p.returncode, 1)
        self.assertIn("brew install uv", p.stderr)
        self.assertIn("curl -LsSf https://astral.sh/uv/install.sh | sh", p.stderr)

    def test_no_python3_at_all(self):
        p = self.run_sh("--dry-run")
        self.assertEqual(p.returncode, 1)
        self.assertIn("There is no python3 on PATH.", p.stderr)

    def test_old_python3_and_uv_finds_one(self):
        self.old_python3()
        self.fake_uv(finds=self.real_python)
        p = self.run_sh("--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        first = p.stdout.splitlines()[2]
        self.assertTrue(first.startswith("  Python source: found by uv"), first)
        self.assertIn(self.real_python, first)
        self.assertNotIn("0. download", p.stdout)
        self.assertEqual(self.uv_calls(), ['--no-cache python find --no-python-downloads >=3.10'])

    def test_old_python3_and_uv_finds_none_plans_a_download_but_dry_run_does_not(self):
        self.old_python3()
        self.fake_uv(finds=None)
        p = self.run_sh("--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        lines = p.stdout.splitlines()
        self.assertEqual(lines[1], "Plan:")
        self.assertTrue(lines[2].startswith("  Python source: to be downloaded by uv"), lines[2])
        self.assertIn(f"  0. download Python 3.12 with uv:  {self.fake}/uv --no-cache python install --no-bin 3.12", p.stdout)
        self.assertIn("a standalone Python kept in uv's own folder (/fake-uv-home/python); no sudo; "
                      "the system Python is not touched", p.stdout)
        self.assertIn("install.sh --uninstall does not remove it; remove it with: uv python uninstall 3.12", p.stdout)
        self.assertIn("(dry run: nothing changed)", p.stdout)
        self.assertFalse(any("python install" in c for c in self.uv_calls()), self.uv_calls())
        self.assertEqual(self.uv_calls(), ["--no-cache python find --no-python-downloads >=3.10", "--no-cache python dir"])
        self.assertEqual(os.listdir(self.home), [])

    def test_no_uv_flag_skips_uv_even_when_it_could_help(self):
        old = self.old_python3()
        self.fake_uv(finds=self.real_python)
        p = self.run_sh("--dry-run", "--no-uv")
        self.assertEqual(p.returncode, 1, p.stdout)
        self.assertIn(f"python3 is {old} (Python 3.9.6), which is older than 3.10.", p.stderr)
        self.assertIn("uv: not used (--no-uv).", p.stderr)
        self.assertIn("run this script again without --no-uv", p.stderr)
        self.assertEqual(self.uv_calls(), [])

    def test_old_python3_but_python312_on_path(self):
        self.old_python3()
        (self.fake / "python3.12").symlink_to(self.real_python)
        self.fake_uv(finds=None)
        p = self.run_sh("--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("  Python source: found on PATH as python3.12; Python", p.stdout.splitlines()[2])
        self.assertIn(f"at {self.fake}/python3.12", p.stdout)
        self.assertEqual(self.uv_calls(), [])

    def test_python_flag_pointing_at_an_old_python_fails(self):
        old = self.old_python3("oldpy")
        self.fake_uv(finds=self.real_python)
        p = self.run_sh("--dry-run", "--python", str(old))
        self.assertEqual(p.returncode, 1)
        self.assertIn(f"--python {old} is Python 3.9.6, older than 3.10", p.stderr)
        self.assertEqual(self.uv_calls(), [])

    def test_python_flag_not_executable_fails(self):
        p = self.run_sh("--dry-run", "--python", str(self.fake / "nothing-here"))
        self.assertEqual(p.returncode, 1)
        self.assertIn("not an executable file", p.stderr)

    def test_python_flag_new_enough_is_named_as_the_source(self):
        self.old_python3()
        p = self.run_sh("--dry-run", "--python", self.real_python)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertTrue(p.stdout.splitlines()[2].startswith("  Python source: given with --python; Python"))

    def test_uninstall_plan_mentions_a_python_uv_downloaded(self):
        venv = self.home / ".local" / "share" / "navagent" / "venv"
        venv.mkdir(parents=True)
        (venv / ".navagent-install-sh").write_text(
            "installed by NavAgent install.sh\npython: /x (to be downloaded by uv)\n"
            "that Python was downloaded by uv; remove it with: uv python uninstall 3.12\n")
        p = self.run_sh("--uninstall", "--dry-run")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn("the Python 3.12 that uv downloaded for it (remove it with: uv python uninstall 3.12)", p.stdout)

    def test_help_lists_no_uv(self):
        p = self.run_sh("--help")
        self.assertEqual(p.returncode, 0)
        self.assertIn("--no-uv", p.stdout)
        self.assertIn("This script never installs uv or Python itself.", p.stdout)


FAKE_PY = r'''#!/bin/sh
case "$1" in
    -c)
        case "$2" in
            *version_info*) echo "3.12.0 1" ;;
            *"import venv"*) exit 0 ;;
            *python_version*) echo "3.12.0" ;;
        esac ;;
    -m)
        if [ "$2" = venv ]; then
            mkdir -p "$3/bin"
            cp "$0" "$3/bin/python"
            exit 0
        fi
        if [ "$2" = pip ]; then
            d="$(dirname "$0")"
            for c in navagent-chat navagent-doctor; do
                printf '#!/bin/sh\n' > "$d/$c"
                chmod 755 "$d/$c"
            done
            exit 0
        fi ;;
esac
'''


@unittest.skipIf(shutil.which("bash") is None, "bash not available")
@unittest.skipIf(IS_ROOT, ROOT_REASON)
class TestPathHint(unittest.TestCase):
    """After installing, a bin dir that is not on PATH gets two lines: one for this terminal and one that adds it for
    new terminals, for the user's shell (user request 2026-12-20 round 5, item 6). The script edits no startup file.
    Offline: a fake python3 plays venv and pip."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.home.mkdir()
        self.tools = root / "tools"
        self.tools.mkdir()
        for t in TOOLS + ("dirname", "cp", "chmod"):
            found = shutil.which(t)
            if found:
                (self.tools / t).symlink_to(found)
        fake = root / "fake"
        fake.mkdir()
        (fake / "python3").write_text(FAKE_PY)
        (fake / "python3").chmod(0o755)
        self.path = f"{fake}:{self.tools}"

    def tearDown(self):
        self.tmp.cleanup()

    def install(self, shell, extra_path=""):
        env = {"HOME": str(self.home), "PATH": self.path + extra_path, "SHELL": shell}
        return subprocess.run([shutil.which("bash"), str(SCRIPT), "--yes", "--source", "/nowhere"], env=env,
                              capture_output=True, text=True, timeout=60)

    def assert_no_startup_file_changed(self):
        for f in (".zshrc", ".bashrc", ".bash_profile", ".profile"):
            self.assertFalse((self.home / f).exists(), f)

    def test_zsh(self):
        p = self.install("/bin/zsh")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(f"note: {self.home}/.local/bin is not on your PATH", p.stdout)
        self.assertIn("  for this terminal, now:\n    export PATH=\"$HOME/.local/bin:$PATH\"\n", p.stdout)
        self.assertIn("    echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> ~/.zshrc\n", p.stdout)
        self.assertIn("This script does not change your shell settings", p.stdout)
        self.assert_no_startup_file_changed()

    def test_bash_on_linux(self):
        (self.tools / "uname").unlink()
        (self.tools / "uname").write_text("#!/bin/sh\necho Linux\n")
        (self.tools / "uname").chmod(0o755)
        p = self.install("/bin/bash")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("    echo 'export PATH=\"$HOME/.local/bin:$PATH\"' >> ~/.bashrc\n", p.stdout)
        self.assert_no_startup_file_changed()

    def test_bash_on_macos_uses_bash_profile(self):
        (self.tools / "uname").unlink()
        (self.tools / "uname").write_text("#!/bin/sh\necho Darwin\n")
        (self.tools / "uname").chmod(0o755)
        p = self.install("/bin/bash")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn(">> ~/.bash_profile\n", p.stdout)

    def test_other_shell_gets_the_line_without_a_file(self):
        p = self.install("/usr/bin/fish")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertIn("add this line to your shell's startup file", p.stdout)
        self.assertNotIn(">> ~/", p.stdout)

    def test_no_hint_when_bin_dir_is_on_path(self):
        p = self.install("/bin/zsh", extra_path=f":{self.home}/.local/bin")
        self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
        self.assertNotIn("is not on your PATH", p.stdout)
        self.assertIn("installed: navagent-chat navagent-doctor", p.stdout)


if __name__ == "__main__":
    unittest.main()


@unittest.skipIf(shutil.which("bash") is None, "bash not available")
class TestRootRefusal(unittest.TestCase):
    """As root the script stops before doing anything, in every mode (maintenance round item 3, 2026-12-22).
    A fake ``id`` that answers 0 plays root, so this also runs for a normal user; as real root it uses the real id."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.home = root / "home"
        self.home.mkdir()
        self.tools = root / "tools"
        self.tools.mkdir()
        for t in TOOLS:
            found = shutil.which(t)
            if found and t != "id":
                (self.tools / t).symlink_to(found)
        fake_id = self.tools / "id"
        fake_id.write_text('#!/bin/sh\n[ "$1" = "-u" ] && { echo 0; exit 0; }\necho "uid=0(root) gid=0(root)"\n')
        fake_id.chmod(0o755)

    def tearDown(self):
        self.tmp.cleanup()

    def test_root_is_refused_in_every_mode(self):
        for args in ((), ("--dry-run",), ("--yes",), ("--uninstall",)):
            with self.subTest(args=args):
                env = {"HOME": str(self.home), "PATH": str(self.tools)}
                p = subprocess.run([shutil.which("bash"), str(SCRIPT), *args], env=env, capture_output=True,
                                   text=True, timeout=60)
                self.assertEqual(p.returncode, 1, p.stdout + p.stderr)
                self.assertIn("do not run as root or with sudo", p.stderr)
                self.assertEqual(list(self.home.iterdir()), [])
