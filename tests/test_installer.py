import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SHELL = os.environ.get("INSTALLER_SHELL", "powershell" if os.name == "nt" else "/bin/bash")
IS_BASH = Path(SHELL).stem == "bash"
SCRIPT = "install.sh" if IS_BASH else "install.ps1"
SKILL = Path("skills", "itr-wala")


class InstallerTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.project = self.root / "tax [2026]"
        self.project.mkdir()
        self.env = dict(os.environ, ITR_WALA_NO_FETCH="1", HOME=str(self.root),
                        USERPROFILE=str(self.root), CODEX_HOME=str(self.root / "custom codex"))

    def install(self, *args, checkout=ROOT, expect_success=True):
        command = [SHELL]
        if not IS_BASH:
            command.extend(["-NoProfile", "-ExecutionPolicy", "Bypass", "-File"])
        result = subprocess.run(command + [str(checkout / SCRIPT), *map(str, args)],
                                cwd=self.project, env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, timeout=120)
        self.assertEqual(result.returncode == 0, expect_success,
                         result.stdout.decode(errors="replace"))

    def test_project_install_and_reinstall(self):
        self.install("--here", "all")
        installed = self.project / ".claude" / SKILL
        (installed / "obsolete").touch()
        self.install("--project", self.project, "all")
        self.assertFalse((installed / "obsolete").exists())
        source = ROOT / SKILL
        for agent in [".claude", ".agents", ".gemini"]:
            target = self.project / agent / SKILL
            for path in source.rglob("*"):
                if path.is_file() and "__pycache__" not in path.parts and path.suffix != ".pyc":
                    self.assertEqual(path.read_bytes(), (target / path.relative_to(source)).read_bytes())
            subprocess.run([sys.executable, "-B", str(target / "scripts/test_tax_engine.py")],
                           check=True)
        self.assertFalse((self.root / "custom codex").exists())

    def test_global_codex_location(self):
        self.install("codex")
        for parent in [self.root / ".agents", self.root / "custom codex"]:
            self.assertTrue((parent / SKILL / "SKILL.md").is_file())
        self.assertFalse((self.project / ".agents").exists())

    def test_relative_project_uses_callers_directory(self):
        nested = self.project / "second [folder]"
        nested.mkdir()
        self.install("--project" if IS_BASH else "-Project", nested.name)
        self.assertTrue((nested / ".claude" / SKILL / "SKILL.md").is_file())

    @unittest.skipIf(IS_BASH, "PowerShell runspace location")
    def test_here_uses_interactive_location(self):
        env = dict(self.env, TEST_PROJECT=str(self.project), TEST_INSTALLER=str(ROOT / SCRIPT))
        subprocess.run([SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                        "Set-Location -LiteralPath $env:TEST_PROJECT; & $env:TEST_INSTALLER -Here; exit $LASTEXITCODE"],
                       cwd=self.root, env=env, check=True, timeout=120)
        self.assertTrue((self.project / ".claude" / SKILL / "SKILL.md").is_file())

    @unittest.skipIf(IS_BASH, "PowerShell command-line invocation")
    def test_command_from_bracketed_directory(self):
        env = dict(self.env, TEST_INSTALLER=str(ROOT / SCRIPT))
        result = subprocess.run([SHELL, "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command",
                                 "& $env:TEST_INSTALLER -Here; exit $LASTEXITCODE"],
                                cwd=self.project, env=env, capture_output=True, timeout=120)
        if result.returncode == 0:
            self.assertTrue((self.project / ".claude" / SKILL / "SKILL.md").is_file())
        else:
            self.assertIn(b"Use -Project with an absolute path", result.stderr)
            self.assertFalse((self.project / ".claude").exists())

    def test_conflicting_file_survives(self):
        dest = self.project / ".claude" / SKILL
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"keep")
        self.install("--here", expect_success=False)
        self.assertEqual(dest.read_bytes(), b"keep")

    def test_unrelated_directory_survives(self):
        dest = self.project / ".claude" / SKILL
        dest.mkdir(parents=True)
        note = dest / ".notes"
        note.write_bytes(b"keep")
        (dest / "SKILL.md").write_text("another skill")
        self.install("--here", expect_success=False)
        self.assertEqual(note.read_bytes(), b"keep")

    def link_directory(self, link, target):
        if os.name == "nt":
            subprocess.run(["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True)
        else:
            link.symlink_to(target, target_is_directory=True)

    def test_link_to_another_install_is_preserved(self):
        other = self.root / "other install"
        (other / "scripts").mkdir(parents=True)
        (other / "scripts/tax_engine.py").touch()
        (other / "SKILL.md").write_bytes(b"keep")
        link = self.project / ".claude" / SKILL
        link.parent.mkdir(parents=True)
        self.link_directory(link, other)
        self.install("--here", expect_success=False)
        self.assertTrue(link.samefile(other))
        self.assertEqual((other / "SKILL.md").read_bytes(), b"keep")

    def test_source_visible_through_link_is_preserved(self):
        checkout = self.root / "checkout"
        source = checkout / SKILL
        (source / "scripts").mkdir(parents=True)
        shutil.copyfile(ROOT / SCRIPT, checkout / SCRIPT)
        (source / "SKILL.md").write_bytes(b"source")
        (source / "scripts/test_tax_engine.py").write_text("raise SystemExit(0)")
        link = self.project / ".agents" / "skills"
        link.parent.mkdir()
        self.link_directory(link, source.parent)
        self.install("--here", "codex", checkout=checkout)
        self.assertEqual((source / "SKILL.md").read_bytes(), b"source")

    def test_failed_self_test_preserves_previous_install(self):
        checkout = self.root / "checkout"
        source = checkout / SKILL
        (source / "scripts").mkdir(parents=True)
        shutil.copyfile(ROOT / SCRIPT, checkout / SCRIPT)
        (source / "SKILL.md").write_text("test skill")
        (source / "scripts/test_tax_engine.py").write_text("raise SystemExit(1)")
        dest = self.project / ".claude" / SKILL
        (dest / "scripts").mkdir(parents=True)
        (dest / "SKILL.md").write_text("previous skill")
        (dest / "scripts/tax_engine.py").touch()
        (dest / "previous").write_bytes(b"keep")
        self.install("--here", checkout=checkout, expect_success=False)
        self.assertEqual((dest / "previous").read_bytes(), b"keep")
        self.assertEqual((dest / "SKILL.md").read_text(), "previous skill")
        self.assertEqual(list(dest.parent.iterdir()), [dest])


if __name__ == "__main__":
    unittest.main()
