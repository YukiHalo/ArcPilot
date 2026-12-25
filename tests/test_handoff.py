"""Exercise the public entry points with isolated state, including fresh processes."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arcpilot import handoff

ROOT = Path(__file__).resolve().parents[1]


class BoardTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        env = patch.dict(os.environ, ARCPILOT_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.key = ["--project", "demo", "--board", "main"]

    def cli(self, cmd, *args, key=None, fail=False, standalone=False):
        entry = (["-I", str(ROOT/"arcpilot"/"handoff.py")] if standalone
                 else ["-m", "arcpilot"])
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", *entry, cmd,
                               *(self.key if key is None else key), *args],
                              capture_output=True, encoding="utf8", cwd=ROOT)
        if fail:
            self.assertNotEqual(proc.returncode, 0)
            self.assertNotIn("Traceback", proc.stderr)
            return proc.stderr
        self.assertEqual(proc.returncode, 0, proc.stderr)
        return json.loads(proc.stdout)

    def init(self, *args):
        return self.cli("checkpoint", "--rev", "0", "--goal", "试做两路采样",
                        "--stage", "research", "--todo", "选型比价", *args)

    def test_resume_in_new_process(self):
        self.init("--decision", "package=0402", "--protect", "R1=第一路我刚挪过，别动它",
                  "--constraint", "size=板宽固定", "--evidence", "requirements=笔记第 1 项")
        self.cli("checkpoint", "--rev", "1", "--done", "选型比价", "--todo", "画两路采样",
                 "--page", "p1", "--baseline", "snap-a", "--stage", "schematic")
        r = self.cli("next", "继续", standalone=True)
        self.assertEqual(r, self.cli("next"))
        b = r["state"]
        self.assertEqual((b["revision"], b["page"], b["baseline"]), (2, "p1", "snap-a"))
        self.assertEqual(b["decisions"]["package"], "0402")
        self.assertEqual(b["constraints"]["size"], "板宽固定")
        self.assertEqual(b["protected"]["R1"], "第一路我刚挪过，别动它")
        self.assertEqual(b["todo"], ["画两路采样"])
        self.assertEqual(b["done"], ["选型比价"])
        self.assertNotIn("requirements", r["missing"])
        self.assertIn("SCH-NOTE", r["rules"])
        self.assertIn(40, [c["id"] for c in r["required_cases"]])
        self.assertFalse(r["can_write"])

    def test_review_keeps_active_stage_without_changing_an_explicit_scope(self):
        self.init()
        for rev, stage, key in [(1, "schematic", "SCH-LABEL"), (2, "pcb", "PCB-RETURN")]:
            self.cli("checkpoint", "--stage", stage, "--rev", str(rev))
            r = self.cli("next", "再跑一下 DRC")
            self.assertIn("review", r["actions"])
            self.assertIn(key, r["rules"])
            self.assertFalse(r["can_write"])
            self.assertIn("visual", r["missing"])
            if stage == "pcb":
                self.assertIn("return", r["missing"])
        self.assertNotIn("pcb", self.cli("next", "只复核原理图，PCB 别动")["actions"])

    def test_no_pending_task_is_visible_even_with_a_valid_board_record(self):
        self.cli("checkpoint", "--rev", "0", "--stage", "pcb", "--goal", "measure",
                 "--page", "board1", "--baseline", "empty-pcb", "--constraint", "J1=left fixed")
        result = self.cli("next", "继续")
        self.assertIn("todo", result["missing"])
        self.assertIn("待办", result["next"])
        self.assertNotIn("todo", self.cli("next", "复核 PCB")["missing"])
        self.cli("checkpoint", "--rev", "1", "--todo", "核对回流", "--protect", "J1=左侧固定")
        pending = self.cli("next", "继续")
        self.assertNotIn("todo", pending["missing"])
        self.assertEqual(pending["task"], "核对回流")
        self.assertIn("J1", pending["state"]["protected"])

    def test_drawing_after_budget(self):
        self.init()
        r = self.cli("next", "画吧")
        self.assertIn("SCH-ZONE", r["rules"])
        self.assertIn("SCH-REPEAT", r["rules"])
        self.assertIn("SCH-NET", r["rules"])
        self.assertIn("page", r["missing"])
        self.assertEqual(self.cli("next")["state"]["stage"], "research")
        self.assertNotIn("SCH-ZONE", self.cli("next", "先别画吧")["rules"])

    def test_board_and_project_isolation(self):
        self.cli("next", fail=True)
        self.assertEqual(list(self.home.iterdir()), [])
        self.init("--decision", "mode=低功耗")
        for project, board in (("demo", "other"), ("other", "main")):
            key = ["--project", project, "--board", board]
            self.cli("next", key=key, fail=True)
            self.cli("checkpoint", "--rev", "0", "--stage", "intake", "--goal", board, key=key)
            self.assertEqual(self.cli("next", key=key)["state"]["decisions"], {})

    def test_stale_or_invalid_update_is_atomic(self):
        self.init("--protect", "R1=保留")
        for rev, args in (("0", ["--goal", "旧会话"]), ("1", ["--done", "不存在"]),
                          ("1", ["--protect", "r1=冲突"]), ("1", ["--decision", "bad"]),
                          ("1", ["--todo", "  "]), ("1", ["--baseline", "orphan"])):
            self.cli("checkpoint", "--rev", rev, *args, fail=True)
        with patch.object(handoff, "serialize", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                handoff.save("demo", "main", 1, {"goal": "中断", "revise": ["goal"]})
        self.assertEqual(self.cli("next")["state"]["revision"], 1)
        self.assertEqual(self.cli("next")["state"]["protected"], {"R1": "保留"})

    def test_page_change_drops_page_specific_proof(self):
        self.init("--page", "p1", "--baseline", "v1", "--evidence", "layout=图1",
                  "--evidence", "requirements=任务1")
        self.cli("checkpoint", "--rev", "1", "--page", "p2")
        state = self.cli("next")["state"]
        self.assertIsNone(state["baseline"])
        self.assertEqual(state["evidence"], {"requirements": "任务1"})

    def test_two_writers_one_revision(self):
        self.init()
        cmd = [sys.executable, "-B", "-X", "utf8", "-m", "arcpilot", "checkpoint",
               *self.key, "--rev", "1", "--todo"]
        children = [subprocess.Popen(cmd + [task], cwd=ROOT, stdout=subprocess.PIPE,
                                     stderr=subprocess.PIPE, encoding="utf8")
                    for task in ("方案甲", "方案乙")]
        outputs = [child.communicate(timeout=20) for child in children]
        self.assertEqual(sorted(p.returncode for p in children), [0, 2])
        self.assertEqual(sum("stale revision" in err for _, err in outputs), 1)
        state = self.cli("next")["state"]
        self.assertEqual(state["revision"], 2)
        self.assertEqual(len(state["todo"]), 2)

    def test_manual_finish_includes_handoff_and_review(self):
        self.cli("checkpoint", "--rev", "0", "--goal", "采样", "--stage", "pcb")
        for task in ("我手动调整好了，继续把板子做完", "请验收 PCB"):
            result = self.cli("next", "--brief", task, standalone=True)
            self.assertTrue({"pcb", "review"} <= set(result["actions"]))
            self.assertIn("return", result["missing"])
            self.assertIn("visual", result["missing"])
            self.assertIn("原始", result["rules"]["PCB-LOCK"])
            self.assertIn("pcb_diff.py", result["rules"]["PCB-LOCK"])
            self.assertFalse(result["can_write"])
        for task in ("我手动调整好了，先别把板子做完", "只把预算做完"):
            self.assertNotIn("review", self.cli("next", task)["actions"])

    def test_casual_resume_restores_todo_and_decisions(self):
        self.init("--issue", "feel=每圈几格待确认", "--pin-action", "schematic")
        for phrase in ("继续吧", "行，那就接着做。", "好，那就继续推进吧",
                       "OK，那继续吧，有什么需要我决定或者处理的吗？"):
            with self.subTest(phrase=phrase):
                result = self.cli("next", "--brief", phrase, standalone=True)
                self.assertEqual(result["task"], "选型比价")
                self.assertIn("SCH-ZONE", result["rules"])
                self.assertIn("每圈几格待确认", result["state"]["issues"].values())
                self.assertFalse(result["can_write"])

    def test_casual_resume_does_not_swallow_limits(self):
        self.init("--pin-action", "schematic")
        for phrase in ("先别继续", "继续，只查库存", "好，继续布线，别动 J1", "不要继续吧"):
            with self.subTest(phrase=phrase):
                result = self.cli("next", phrase)
                self.assertEqual(result["task"], phrase)
                self.assertNotIn("SCH-ZONE", result["rules"])

    def test_resume_keeps_stage_and_new_action_rules(self):
        self.init()
        self.cli("checkpoint", "--rev", "1", "--stage", "schematic", "--page", "first",
                 "--baseline", "a", "--zone", "采样", "--reference", "A", "--alignment", "同列")
        r = self.cli("next", "继续")
        self.assertIn("SCH-ZONE", r["rules"])
        self.assertIn("COST", r["rules"])
        self.assertNotIn("zone", r["missing"])
        self.cli("checkpoint", "--rev", "2", "--baseline", "b")
        self.assertIn("zone", self.cli("next")["missing"])
