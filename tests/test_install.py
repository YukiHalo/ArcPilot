import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest

ROOT = Path(__file__).resolve().parents[1]


class FirstRun(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name) / "一个 空目录"
        self.project.mkdir()
        self.env = dict(os.environ, ARCPILOT_HOME=str(self.project / "private"),
                        EDA_CLI=str(self.project / "missing"))
        self.skill = self.project / ".agents/skills/arcpilot"
        self.entry = self.project / "AGENTS.md"

    def run_py(self, *args, fail=False):
        p = subprocess.run([sys.executable, "-I", "-B", "-X", "utf8", *args],
                           cwd=self.project, capture_output=True, env=self.env, encoding="utf8")
        if fail:
            self.assertNotEqual(p.returncode, 0)
            self.assertNotIn("Traceback", p.stderr)
            return p.stderr
        self.assertEqual(p.returncode, 0, p.stderr)
        return json.loads(p.stdout)

    def install(self, *args, **kw):
        return self.run_py(ROOT / "install.py", "--project", self.project, *args, **kw)

    def test_check_is_read_only(self):
        result = self.run_py(ROOT / "install.py", "--check")
        self.assertTrue(result["ready"])
        self.assertEqual(list(self.project.iterdir()), [])

    def test_install_and_handoff_without_eda(self):
        self.assertEqual(self.install()["status"], "installed")
        self.assertTrue((self.skill / "SKILL.md").is_file())
        self.assertTrue((self.skill / "references/simulation.md").is_file())
        out = self.run_py(self.skill / "simulation.py", "--r-ohm", "1000", "--c-nf", "100",
                          "--r-pct", "1", "--c-pct", "10", "--sample-us", "550", "--max-error-pct", "1")
        self.assertTrue(out["passed"])
        r = self.run_py(self.skill, "start", "--eda", "想做一块双层板，预算十五元")
        self.assertTrue(r["ready"])
        self.assertFalse(r["eda"]["ready"])
        self.assertFalse(r["can_write"])
        self.assertTrue({"BOARD", "COST"} <= r["rules"].keys())
        self.assertFalse(Path(self.env["ARCPILOT_HOME"]).exists())
        keys = ["--project", "demo", "--board", "one"]
        self.run_py(self.skill, "checkpoint", *keys, "--rev", "0", "--goal", "采样",
                    "--stage", "intake", "--todo", "询价", "--protect", "J1=我调过")
        self.assertEqual(self.install()["status"], "unchanged")
        plan = self.run_py(self.skill, "next", "--brief", *keys, "继续吧")
        self.assertEqual(plan["task"], "询价")
        self.assertEqual(plan["state"]["protected"]["J1"], "我调过")
        self.assertIn("todo", self.run_py(self.skill, "start", "继续")["missing"])

    def test_keep_project_rules_and_local_edits(self):
        original = b"\xef\xbb\xbf# project\r\nkeep this"
        self.entry.write_bytes(original)
        self.install()
        first = self.entry.read_bytes()
        self.assertTrue(first.startswith(original))
        self.assertIn(b".agents/skills/arcpilot/SKILL.md", first)
        self.install()
        self.assertEqual(first, self.entry.read_bytes())
        p = self.skill / "SKILL.md"
        p.write_text("local edit", encoding="utf8")
        self.install("--update", fail=True)
        self.assertEqual("local edit", p.read_text(encoding="utf8"))

    def test_existing_unmanaged_path_is_untouched(self):
        self.skill.mkdir(parents=True)
        (self.skill / "user.txt").write_text("keep", encoding="utf8")
        self.install(fail=True)
        self.assertFalse(self.entry.exists())
        self.assertEqual([p.name for p in self.skill.iterdir()], ["user.txt"])

    def test_update_existing_clean_install(self):
        import shutil
        # Simulate a second release in a separate checkout.
        source = self.project / "source"
        shutil.copytree(ROOT / "arcpilot", source / "arcpilot")
        shutil.copyfile(ROOT / "install.py", source / "install.py")
        self.install()
        copy = source / "arcpilot/SKILL.md"
        copy.write_text(copy.read_text(encoding="utf8") + "\nTest version", encoding="utf8")
        cmd = [source / "install.py", "--project", self.project]
        self.run_py(*cmd, fail=True)
        self.assertEqual(self.run_py(*cmd, "--update")["status"], "updated")
        self.assertEqual(copy.read_bytes(), (self.skill / "SKILL.md").read_bytes())

    def test_reject_symlink_target(self):
        outside = self.project / "other"
        outside.mkdir()
        try:
            (self.project / ".agents").symlink_to(outside, target_is_directory=True)
        except OSError:
            if sys.platform != "win32":
                raise
            # Windows junctions do not require developer mode.
            import _winapi
            _winapi.CreateJunction(str(outside), str(self.project / ".agents"))
        try:
            self.install(fail=True)
            self.assertEqual(list(outside.iterdir()), [])
        finally:
            link = self.project / ".agents"
            link.unlink() if link.is_symlink() else link.rmdir()
