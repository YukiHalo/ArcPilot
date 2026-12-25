import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from arcpilot import guide, styles


class GuideStyleTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.env = patch.dict(os.environ, {"ARCPILOT_HOME": tmp.name})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.local = styles.local_path()
        self.board = self.root / "board.json"
        self.once = self.root / "once.json"
        self.local.write_text(styles.encode(dict(silk="outline", vias="local", turns="45")), "utf8")
        self.board.write_text(styles.encode(dict(vias="aligned", turns="arc")), "utf8")
        self.once.write_text(styles.encode(dict(turns="45", power="rounded")), "utf8")

    def test_precedence_and_no_mutation(self):
        before = {p: p.read_bytes() for p in self.root.iterdir()}
        result = guide.guide("PCB布线", board_style=self.board, style=self.once)
        self.assertEqual(result["style"]["preferences"],
                         dict(vias="aligned", turns="45", power="rounded", silk="outline"))
        self.assertEqual(result["style"]["sources"],
                         dict(vias="board", turns="task", power="task", silk="personal"))
        self.assertFalse(result["can_write"])
        self.assertIn("PCB-RETURN", result["rules"])
        self.assertEqual(before, {p: p.read_bytes() for p in self.root.iterdir()})
        self.assertEqual(guide.guide("整理过孔")["style"]["preferences"]["vias"], "local")
        self.assertNotIn(str(self.root), str(result))

    def test_no_implicit_project_and_no_personal_defaults(self):
        self.local.unlink()
        self.assertEqual(guide.guide("处理铺铜")["style"]["preferences"], {})
        self.assertFalse(self.local.exists())

    def test_unrelated_task_never_reads_style(self):
        with patch("arcpilot.styles.load", side_effect=AssertionError("unexpected style read")):
            for task in ("只比较两种电源方案", "画两路采样", "继续"):
                self.assertNotIn("style", guide.guide(task))
            with self.assertRaises(ValueError):
                guide.guide("只对比成本", style=self.once)

    def test_forbidden_preference_cannot_override_clearance(self):
        self.once.write_text(styles.encode({"clearance": "zero"}), "utf8")
        with self.assertRaises(ValueError):
            guide.guide("PCB", style=self.once)

    def test_standalone_style(self):
        data = subprocess.check_output([sys.executable, "-B", "-X", "utf8", str(Path(guide.__file__)),
                                        "摆件", "--board-style", str(self.board),
                                        "--style", str(self.once)], cwd=self.root)
        self.assertEqual(json.loads(data), guide.guide("摆件", board_style=self.board, style=self.once))
