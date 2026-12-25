"""Plan only. The simulator must receive nothing on a blocked path."""
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arcpilot import handoff, planning

ROOT = Path(__file__).resolve().parents[1]


class PlanTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, ARCPILOT_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.keys = ("demo", "main")
        self.spec = dict(op="draw", rev=1, page="p1", baseline="v1", targets=["R2"],
                         intent="补第二路，保持第一路不变")
        self.seed = dict(goal="两路分压", stage="schematic", page="p1", baseline="v1",
                         zone="按相分组", reference="第一路", alignment="端口同列",
                         protect=["R1=我已经调好了"], evidence=["requirements=功能表", "selection=选型表"])

    def plan(self, **change):
        return planning.build(handoff.read_board(*self.keys), **{**self.spec, **change})

    def test_missing_layout_after_research(self):
        handoff.save(*self.keys, 0, {"goal": "两路采样", "stage": "research"})
        r = self.plan()
        self.assertIn("SCH-ZONE", r["rules"])
        self.assertTrue({"zone", "alignment", "reference", "selection"} <= set(r["missing"]))
        self.assertIn("stage", r["blocked"])
        self.assertEqual(r["simulation"], [])
        self.assertFalse(r["can_write"])

    def test_simulation_and_isolated_entry_are_identical(self):
        handoff.save(*self.keys, 0, self.seed)
        r = self.plan()
        self.assertEqual(len(r["simulation"]), 1)
        self.assertFalse(r["can_write"])
        self.assertFalse(r["evidence_verified"])
        self.assertIn("SCH-NET", r["rules"])
        self.assertEqual(handoff.read_board(*self.keys)["revision"], 1)
        for entry in (["-m", "arcpilot"], ["-I", "arcpilot/handoff.py"]):
            raw = subprocess.check_output([sys.executable, "-B", "-X", "utf8", *entry, "plan",
                    "--project", "demo", "--board", "main", "--rev", "1", "--op", "draw",
                    "--page", "p1", "--baseline", "v1", "--target", "R2",
                    "--intent", self.spec["intent"]], cwd=ROOT)
            self.assertEqual(r, json.loads(raw))

    def test_fresh_snapshot_catches_a_manual_edit_without_a_revision_change(self):
        snapshot = Path(os.environ["ARCPILOT_HOME"]) / "readback.txt"
        cmd = [sys.executable, "-B", "-X", "utf8", "-m", "arcpilot"]
        keys = ["--project", "demo", "--board", "main", "--page", "p1",
                "--snapshot", str(snapshot)]
        first = [*cmd, "checkpoint", *keys, "--rev", "0", "--goal", "RC", "--stage",
                 "schematic", "--zone", "RC", "--reference", "A", "--alignment", "ports",
                 "--evidence", "requirements=spec", "--evidence", "selection=parts"]
        plan = [*cmd, "plan", *keys, "--rev", "1", "--op", "draw", "--target", "R2",
                "--intent", "draw B"]
        snapshot.write_bytes(b"")
        self.assertNotEqual(subprocess.run(first, cwd=ROOT, capture_output=True).returncode, 0)
        snapshot.write_bytes(b"R1 x=10")
        subprocess.check_output(first, cwd=ROOT)
        self.assertFalse(json.loads(subprocess.check_output(plan, cwd=ROOT))["blocked"])
        snapshot.write_bytes(b"R1 x=12")
        changed = subprocess.run(plan, cwd=ROOT, capture_output=True)
        self.assertEqual(changed.returncode, 1)
        result = json.loads(changed.stdout)
        self.assertIn("baseline", result["blocked"])
        self.assertFalse(result["simulation"])
        self.assertEqual(handoff.read_board(*self.keys)["revision"], 1)

    def test_protected_and_wrong_scope_do_not_simulate(self):
        handoff.save(*self.keys, 0, self.seed)
        for change in (dict(targets=["R2", "r1"]), dict(targets=["Ｒ１.1"]), dict(page="p2"),
                       dict(baseline="v2"), dict(rev=2), dict(targets=["p1"])):
            with self.subTest(change=change):
                r = self.plan(**change)
                self.assertTrue(r["blocked"])
                self.assertEqual(r["simulation"], [])
        self.assertTrue(self.plan(targets=["R10"])["simulation"])

    def test_invalid_operations_and_free_form_code(self):
        handoff.save(*self.keys, 0, self.seed)
        for change in (dict(op="script"), dict(targets=[]), dict(targets=["*"]),
                       dict(targets=["R2;R1"]), dict(intent=" ")):
            with self.assertRaises(ValueError):
                self.plan(**change)

    def test_part_change_in_pcb_revisits_schematic_and_limits_rechecks(self):
        self.seed.update(stage="pcb")
        self.seed["evidence"].extend(["pinmap=表", "stackup=四层"])
        handoff.save(*self.keys, 0, self.seed)
        r = self.plan(op="replace-part")
        self.assertTrue({"PART-PINS", "SCH-PORT", "SCH-ZONE", "PCB-LOCK"} <= r["rules"].keys())
        self.assertTrue({"pinmap", "bom", "return"} <= set(r["recheck"]))
        self.assertNotIn("requirements", r["recheck"])
        self.assertNotIn("stackup", r["recheck"])
        self.assertTrue(r["simulation"])
        self.assertFalse(self.plan(op="draw")["simulation"])

    def test_add_chip_and_pure_annotation(self):
        handoff.save(*self.keys, 0, self.seed)
        r = self.plan(op="add-chip")
        self.assertTrue({"COST", "PART-PINS", "SCH-NOTE", "SCH-ZONE", "SCH-NET"} <= r["rules"].keys())
        self.assertIn("visual", self.plan(op="annotate")["recheck"])
        self.assertNotIn("bom", self.plan(op="annotate")["recheck"])

    def test_old_plan_changed_object_rules_and_board(self):
        handoff.save(*self.keys, 0, self.seed)
        old = self.plan()["plan_id"]
        self.assertTrue(self.plan(expect=old)["simulation"])
        self.assertFalse(self.plan(expect=old, targets=["C2"])["simulation"])
        with patch.object(planning, "rule_version", return_value="different"):
            self.assertFalse(self.plan(expect=old)["simulation"])
        handoff.save("demo", "other", 0, self.seed)
        other = planning.build(handoff.read_board("demo","other"), expect=old, **self.spec)
        self.assertFalse(other["simulation"])
        handoff.save(*self.keys, 1, {"baseline": "v2", "protect": ["C2=手调"]})
        self.assertFalse(self.plan(expect=old)["simulation"])
        self.assertIn("alignment", self.plan(rev=2, baseline="v2")["missing"])

    def test_missing_rule_blocks_even_when_another_rule_remains(self):
        handoff.save(*self.keys, 0, self.seed)
        with patch.object(planning.guide, "rules_for", return_value={"BASE": "test"}):
            self.assertIn("rules", self.plan()["blocked"])

    def test_cli_blocked_is_nonzero_and_read_only(self):
        handoff.save(*self.keys, 0, self.seed)
        cmd = [sys.executable, "-B", "-X", "utf8", "-m", "arcpilot", "plan",
               "--project", "demo", "--board", "main", "--rev", "1", "--op", "draw",
               "--page", "p1", "--baseline", "v1", "--target", "R1", "--intent", "改第一路"]
        r = subprocess.run(cmd, capture_output=True, cwd=ROOT)
        self.assertEqual(r.returncode, 1)
        self.assertIn("protected", json.loads(r.stdout)["blocked"])
        self.assertEqual(handoff.read_board(*self.keys)["revision"], 1)

    def test_stage_aware_suggestions_before_planning(self):
        state = handoff.save(*self.keys, 0, self.seed)
        for phrase in ("加一颗芯片", "增加一颗电源芯片", "新增一个芯片"):
            r = handoff.task_sheet(state, phrase)
            self.assertTrue({"COST", "PART-PINS", "SCH-ZONE"} <= r["rules"].keys())
        state = handoff.save(*self.keys, 1, {"stage": "pcb"})
        r = handoff.task_sheet(state, "换个封装")
        self.assertTrue({"PCB-LOCK", "PART-PINS", "SCH-ZONE"} <= r["rules"].keys())
        self.assertNotIn("SCH-ZONE", handoff.task_sheet(state, "先别换封装")["rules"])
        self.assertNotIn("SCH-ZONE", handoff.task_sheet(state, "只查价格，先不动原理图")["rules"])

    def test_title_with_spaces_and_protected_page(self):
        self.seed.update(page="第 1 页")
        handoff.save(*self.keys, 0, self.seed)
        self.assertTrue(self.plan(page="第 1 页")["simulation"])
        handoff.save(*self.keys, 1, {"page": "p2", "protect": ["P2=整页保留"]})
        self.assertIn("protected", self.plan(page="p2", rev=2)["blocked"])

    def test_outline_and_human_control_required_on_resume(self):
        self.seed.update(stage="pcb")
        self.seed["evidence"].extend(["pinmap=表", "stackup=双层"])
        handoff.save(*self.keys, 0, self.seed)
        spec = dict(op="route", intent="继续")
        rules = self.plan(**spec)["rules"]
        self.assertIn("不加编辑器锁", rules["PCB-LOCK"])
        self.assertIn("原生矩形", rules.pop("PCB-OUTLINE"))
        with patch.object(planning.guide, "rules_for", return_value=rules):
            failed = self.plan(**spec)
        self.assertIn("PCB-OUTLINE", failed["blocked"]["rules"])
        self.assertFalse(failed["simulation"])

    def test_task_style_is_part_of_plan(self):
        self.seed.update(stage="pcb")
        self.seed["evidence"].extend(["pinmap=表", "stackup=四层"])
        handoff.save(*self.keys, 0, self.seed)
        card = ROOT / "examples" / "silk.json"
        trial = self.plan(op="route", style=card)
        self.assertTrue(trial["simulation"])
        self.assertIn("plan_id", self.plan(op="route", expect=trial["plan_id"])["blocked"])
        self.assertFalse(handoff.styles.local_path().exists())
