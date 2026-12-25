"""Long handoffs, fresh interpreters and rule equivalence without chat history."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arcpilot import guide, handoff, manual, planning

ROOT = Path(__file__).resolve().parents[1]


class CompressionTests(unittest.TestCase):
    key = ("demo", "main")

    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(os.environ, ARCPILOT_HOME=tmp.name)
        env.start()
        self.addCleanup(env.stop)
        self.raw = '  我手调过了。别动。\n“= 继续”也不能改！ 🎛️  '
        self.initial = handoff.save(*self.key, 0, dict(
            stage="schematic", goal="两路采样", page="p1", baseline="A",
            reference="左路", zone="采样", alignment="同列",
            protect=["R1=" + self.raw], decision=["part=沿用原阻值"],
            constraint=["budget=不得超出原价", "other=" + "条件" * 1024],
            evidence=["requirements=任务原件", "selection=选型清单", "visual=截图甲"],
            issue=["pin=供应商引脚图待核对"], pin_action=["parts"],
            todo=["画第二路，网标文字被挡", "核对整页"]))
        self.rev = 1

    def save(self, **changes):
        s = handoff.save(*self.key, self.rev, changes)
        self.rev += 1
        return s

    def cli(self, cmd, *args, standalone=False):
        entry = ["-I", str(ROOT / "arcpilot/handoff.py")] if standalone else ["-m", "arcpilot"]
        return json.loads(subprocess.check_output(
            [sys.executable, "-B", "-X", "utf8", *entry, cmd,
             "--project", self.key[0], "--board", self.key[1], *args],
            cwd=ROOT, encoding="utf8"))

    def test_100_rounds_keep_all_facts_and_rules(self):
        first = handoff.task_sheet(self.initial)
        self.assertIn("SCH-LABEL", first["rules"])
        self.assertIn("PART-PINS", first["rules"])
        tasks = [f"完成 {i} " + "检查。" * 60 for i in range(100)]
        for item in tasks:
            self.save(todo=[item])
            self.save(done=[item])
            current = handoff.read_board(*self.key)
            report = handoff.task_sheet(current, "继续")
            for name in ("actions", "task", "rules", "required_cases", "missing"):
                self.assertEqual(report[name], first[name])
            short = report["state"]
            self.assertEqual(handoff.brief(short), short)
            for name in self.initial.keys() - {"done", "revision", "saved_utc", "manual"}:
                self.assertEqual(short[name], self.initial[name], name)
        self.assertEqual(short["done_count"], 100)
        self.assertEqual(short["done"], tasks[-3:])
        self.assertLess(len(handoff.serialize(short)), len(handoff.serialize(current)) / 4)
        self.assertEqual(report, self.cli("next", "继续", standalone=True))
        self.assertEqual(self.cli("history", "--rev", "201")["state"]["done"], tasks)
        self.assertEqual(self.cli("history", "--rev", "1")["state"], self.initial)
        self.assertEqual(self.cli("next"), report)

    def test_preserve_every_pending_item_no_text_cutoff(self):
        tasks = [f"{i} 待办" for i in range(300)]
        self.save(todo=tasks)
        self.save(done=tasks[:6])
        s = self.cli("next")["state"]
        self.assertEqual(s["todo"], self.initial["todo"] + tasks[6:])
        self.assertEqual(s["protected"]["R1"], self.raw)
        self.assertEqual(len(s["constraints"]["other"]), 2048)

    def test_conflicting_facts_rollback_and_explicit_replacement(self):
        for change in (dict(decision=["part=替代"]), dict(goal="新目标"),
                       dict(constraint=["budget=放宽"]), dict(issue=["pin=已核对"]),
                       dict(resolve=["pin"], issue=["pin=新问题"]), dict(revise=["decision.missing"])):
            with self.assertRaises(ValueError):
                self.save(**change)
        self.assertEqual(handoff.read_board(*self.key), self.initial)
        self.cli("checkpoint", "--rev", "1", "--decision", "part=新阻值",
                 "--revise", "decision.part", "--resolve", "pin", "--unpin-action", "parts")
        report = self.cli("next", "继续")
        self.assertEqual(report["state"]["decisions"]["part"], "新阻值")
        self.assertFalse(report["state"]["issues"])
        self.assertNotIn("PART-PINS", report["rules"])
        self.assertEqual(handoff.read_board(*self.key, 1), self.initial)

    def test_old_proof_archived_not_reused(self):
        self.save(page="p2", stage="pcb", baseline="B", protect=["C1=别动"])
        r = self.cli("next")
        self.assertIn("stackup", r["missing"])
        self.assertIn("PCB-LOCK", r["rules"])
        self.assertNotIn("visual", r["state"]["evidence"])
        self.assertEqual(r["state"]["protected"], {"C1": "别动", "R1": self.raw})
        self.assertEqual(handoff.read_board(*self.key, 1)["evidence"]["visual"], "截图甲")
        with self.assertRaises(ValueError):
            handoff.read_board(*self.key, 999)

    def test_compaction_cannot_unblock_old_plan(self):
        spec = dict(op="draw", rev=1, page="p1", baseline="A", targets=["R2"], intent="补第二路")
        original = planning.build(self.initial, **spec)
        self.assertTrue(original["simulation"])
        self.save(todo=list("甲乙丙丁"))
        s = self.save(done=list("甲乙丙丁"), protect=["R2=刚刚挪过"])
        spec.update(rev=3, targets=["R2.1"])
        r = planning.build(s, **spec, expect=original["plan_id"])
        self.assertEqual(set(r["blocked"]), {"protected", "plan_id"})
        self.assertFalse(r["simulation"])

    def test_originals_retained_and_stages_rebuilt(self):
        key = self.initial["manual"]["version"]
        s = self.save(stage="research")
        self.assertIn("stage", s["manual"]["review"])
        self.assertEqual(s["manual"]["version"], key)
        with closing(sqlite3.connect(handoff.database())) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM manuals").fetchone()[0], 1)
        original = self.cli("manual", "--rev", "1", "--source", "cases.md", standalone=True)
        self.assertEqual(original["source"], guide.cases.BOOK.read_text("utf8"))
        short = self.cli("manual", "--action", "schematic")
        self.assertEqual(short["rules"], guide.rules_for({"schematic"}))
        self.assertFalse(short["can_write"])

    def test_damaged_candidate_never_controls_live_guide(self):
        key = self.initial["manual"]["version"]
        with closing(sqlite3.connect(handoff.database())) as db, db:
            db.execute("UPDATE manuals SET candidate='{}'")
            with self.assertRaisesRegex(ValueError, "damaged"):
                manual.view(db, key, "schematic")
        self.assertIn("SCH-LABEL", self.cli("next")["rules"])

    def test_handbook_change_reindexes_and_retains_original(self):
        path = Path(os.environ["ARCPILOT_HOME"]) / "other.md"
        path.write_text(guide.cases.BOOK.read_text("utf8") + "\n附注", "utf8")
        old = self.initial["manual"]["version"]
        with patch.object(guide.cases, "BOOK", path):
            s = self.save(todo=["继续核对"])
            self.assertNotEqual(s["manual"]["version"], old)
            self.assertIn("new", s["manual"]["review"])
            with closing(sqlite3.connect(handoff.database())) as db:
                self.assertEqual(db.execute("SELECT count(*) FROM manuals").fetchone()[0], 2)
                with self.assertRaisesRegex(ValueError, "changed"):
                    manual.view(db, old, "schematic")
                self.assertNotIn("附注", manual.view(db, old, None, "cases.md")["source"][-5:])

    def test_thresholds(self):
        now = datetime.now(timezone.utc)
        self.assertFalse(manual.triggers({"x.md": "x\n"*1500}, now, now-timedelta(days=30)))
        self.assertEqual(manual.triggers({"x.md": "x\n"*1501}, now), ["lines"])
        self.assertEqual(manual.triggers({"x.md": "测"*54000}, now, now-timedelta(days=31)),
                         ["bytes", "age"])

    def test_all_actions_and_conditional_examples(self):
        index = manual.compile_index()
        self.assertEqual(len(index["index"]), 102)
        for action in guide.PATTERNS:
            for task in ("", "只查价格，先不动原理图", "画网标，文字被挡", "网标",
                         "超时后过孔重开回退", "泪滴", "不布线", "手动调整过孔后地铜没连"):
                live = guide.guide(task, [action])
                view = manual.lookup(index, live["actions"], task)
                self.assertEqual(live["rules"], view["rules"])
                self.assertEqual(live["required_cases"], [
                    {k: v for k, v in p.items() if k not in ("tags", "silent")}
                    for p in view["required_cases"]])
        del index["actions"]["schematic"]["rules"]["SCH-NOTE"]
        with self.assertRaises(ValueError):
            manual.validate(index)

    def test_stage_change_immediately_returns_checklist(self):
        r = self.cli("checkpoint", "--rev", "1", "--stage", "pcb",
                     "--issue", "board=还要复核回流", standalone=True)
        self.assertIn("PCB-RETURN", r["rules"])
        self.assertIn("PART-PINS", r["rules"])
        self.assertEqual(r, self.cli("next", "继续"))

    def test_failed_index_preserves_new_facts_but_stops_plan(self):
        with patch.object(manual, "validate", side_effect=ValueError("rule mismatch")):
            s = self.save(stage="parts", protect=["C1=别动它"])
            s = self.save(stage="schematic")
        self.assertEqual(s["manual_error"], "rule mismatch")
        self.assertEqual(handoff.read_board(*self.key)["protected"]["C1"], "别动它")
        spec = dict(op="draw", page="p1", baseline="A", targets=["R2"], intent="补第二路")
        self.assertIn("manual", planning.build(s, **spec, rev=3)["blocked"])
        fixed = self.save(todo=["再查一次"])
        self.assertNotIn("manual_error", fixed)
        self.assertTrue(planning.build(fixed, **spec, rev=4)["simulation"])

    def test_handbook_evidence_loss_detected(self):
        index = manual.compile_index()
        del index["index"]["98"]["cli_check"]
        with self.assertRaisesRegex(ValueError, "references changed"):
            manual.validate(index)

    def test_old_checkpoint_migrates_without_rewriting_history(self):
        previous = dict(self.initial)
        for field in ("manual", "pinned", "issues"):
            previous.pop(field)
        with closing(sqlite3.connect(handoff.database())) as db, db:
            db.execute("UPDATE checkpoints SET payload=?", (handoff.serialize(previous),))
        self.assertIn("SCH-NOTE", self.cli("next")["rules"])
        s = self.save(issue=["new=待核对"])
        self.assertEqual(s["constraints"], previous["constraints"])
        self.assertEqual(s["protected"], previous["protected"])
        self.assertEqual(handoff.read_board(*self.key, 1), previous)
