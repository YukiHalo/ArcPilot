"""Fault injection against a separate simulated editor, never a production board."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from arcpilot import batches, handoff, planning


class Page:
    def __init__(self):
        self.objects = {f"R{i}": "原文" for i in range(1, 6)}
        self.calls = []
        self.online = True

    def read(self, project, board, page):
        if (project, board, page) != ("demo", "main", "p1"):
            raise ValueError("wrong page")
        return self.objects if self.online else None

    def apply(self, project, board, page, baseline, changes):
        if batches.digest(self.objects) != baseline:
            raise ValueError("manual change")
        self.calls.append(list(changes))
        key = next(iter(changes))
        self.objects[key] = changes[key]
        return True  # Lies about successful completion.


class BatchTests(unittest.TestCase):
    key = ("demo", "main")

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, ARCPILOT_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        self.page = Page()
        self.desired = {f"R{i}": "用途" for i in range(2, 5)}
        self.baseline = batches.digest(self.page.objects)
        s = handoff.save(*self.key, 0, dict(
            goal="采样", stage="schematic", page="p1", baseline=self.baseline,
            zone="采样", alignment="同列", reference="第一路", todo=["画采样", "核网表"],
            protect=["R1=首路别动"], evidence=["requirements=任务", "selection=清单"]))
        self.spec = dict(op="annotate", rev=1, page="p1", baseline=self.baseline,
                         targets=list(self.desired), intent="补用途")
        self.token = planning.build(s, **self.spec)["plan_id"]

    def execute(self, limit=3):
        return batches.run(*self.key, self.token, self.desired, self.page,
                           limit=limit, **self.spec)["batch"]

    def state(self):
        return handoff.read_board(*self.key)

    def test_three_verified_reads_only_retry_missing_targets(self):
        b = self.execute()
        self.assertEqual(b["phase"], "verified")
        self.assertEqual(self.page.calls, [["R2", "R3", "R4"], ["R3", "R4"], ["R4"]])
        self.assertEqual(b["rounds"][-1]["after"], batches.digest(self.page.objects))
        self.assertEqual(self.state()["todo"], ["画采样", "核网表"])
        self.assertEqual(self.state()["revision"], 7)
        with self.assertRaises(ValueError):
            self.execute()
        self.spec["rev"] = 7
        self.assertIn("batch", planning.build(self.state(), **self.spec)["blocked"])

    def test_budget(self):
        for bad in (0, 4, True):
            with self.assertRaises(ValueError):
                self.execute(bad)
        b = self.execute(2)
        self.assertEqual((b["phase"], b["remaining"]), ("limit", ["R4"]))

    def test_no_improvement(self):
        with patch.object(self.page, "apply", return_value=True) as apply:
            self.assertEqual(self.execute()["phase"], "no_progress")
            apply.assert_called_once()

    def test_regression(self):
        orig = self.page.apply
        def apply(*args):
            orig(*args)
            if len(self.page.calls) == 2:
                self.page.objects["R2"] = "原文"
        self.page.apply = apply
        self.assertEqual(self.execute()["phase"], "drift")
        self.assertEqual(len(self.page.calls), 2)

    def test_before_mismatch_and_out_of_scope(self):
        self.desired["R1"] = "改掉"
        with self.assertRaises(ValueError):
            self.execute()
        self.desired.pop("R1")
        self.page.objects["R1"] = "手调"
        with self.assertRaises(ValueError):
            self.execute()
        self.assertFalse(self.page.calls)
        self.assertEqual(self.state()["revision"], 1)

    def test_manual_change_between_rounds(self):
        orig = self.page.read
        def read(*args):
            if len(self.page.calls) == 1 and self.state()["revision"] == 4:
                self.page.objects["R1"] = "手调"
            return orig(*args)
        self.page.read = read
        self.assertEqual(self.execute()["phase"], "drift")
        self.assertEqual(len(self.page.calls), 1)
        self.assertEqual(self.page.objects["R1"], "手调")

    def test_concurrent_protection_wins(self):
        orig = self.page.apply
        def apply(*args):
            orig(*args)
            handoff.save(*self.key, 2, {"protect": ["R3=我来改"]})
        self.page.apply = apply
        with self.assertRaisesRegex(ValueError, "stale"):
            self.execute()
        s = self.state()
        self.assertTrue(handoff.unsettled(s))
        self.assertEqual(s["protected"]["R3"], "我来改")
        self.assertEqual(len(self.page.calls), 1)

    def timeout(self, n, online=True):
        def apply(*args):
            self.page.objects.update(list(self.desired.items())[:n])
            self.page.online = online
            raise TimeoutError()
        with patch.object(self.page, "apply", side_effect=apply) as write:
            b = self.execute()
            write.assert_called_once()
            return b

    def test_timeout_before(self):
        self.assertEqual(self.timeout(0)["phase"], "not_written")

    def test_timeout_partial(self):
        self.assertEqual(self.timeout(1)["phase"], "partial")

    def test_timeout_after(self):
        self.assertEqual(self.timeout(3)["phase"], "applied_pending")

    def test_unknown_blocks_until_independent_read(self):
        b = self.timeout(2, False)
        self.assertEqual(b["phase"], "unknown")
        s = self.state()
        self.assertIn("recover", handoff.task_sheet(s)["actions"])
        self.spec["rev"] = s["revision"]
        self.assertIn("batch", planning.build(s, **self.spec)["blocked"])
        with self.assertRaises(ValueError):
            batches.reconcile(*self.key, "wrong", self.page)
        self.page.online = True
        self.page.objects["R1"] = "手调"
        self.assertEqual(batches.reconcile(*self.key, b["id"], self.page)["batch"]["phase"], "drift")
        self.assertFalse(self.page.calls)

    def test_hard_exit_reopen_and_reconcile_without_replay(self):
        script = """
import os, json
from pathlib import Path
from arcpilot import batches
class Crash:
    def read(self, *args):
        return {f'R{i}': '原文' for i in range(1, 6)}
    def apply(self, *args):
        page = self.read()
        page['R2'] = '用途'
        Path(os.environ['ARCPILOT_HOME'], 'scene').write_text(json.dumps(page))
        os._exit(42)
"""
        script += f"batches.run('demo','main',{self.token!r},{self.desired!r},Crash(),**{self.spec!r})"
        proc = subprocess.run([sys.executable, "-B", "-X", "utf8", "-c", script],
                              cwd=Path(__file__).resolve().parents[1])
        self.assertEqual(proc.returncode, 42)
        s = self.state()
        self.assertTrue(handoff.unsettled(s))
        self.page.objects = json.loads(Path(os.environ["ARCPILOT_HOME"], "scene").read_text())
        b = batches.reconcile(*self.key, s["batch"]["id"], self.page)["batch"]
        self.assertEqual((b["phase"], b["remaining"]), ("partial", ["R3", "R4"]))
        self.assertFalse(self.page.calls)

    def test_unknown_survives_compaction_stage_change_and_fresh_process(self):
        b = self.timeout(1, False)
        self.assertEqual(b["phase"], "unknown")
        s = handoff.save(*self.key, 3, dict(stage="pcb", page="new", protect=["R3=刚挪过"],
                                           todo=list("甲乙丙丁"), issue=["usb=待查"]))
        s = handoff.save(*self.key, 4, dict(done=list("甲乙丙丁")))
        report = json.loads(subprocess.check_output([
            sys.executable, "-I", "-B", "-X", "utf8",
            str(Path(__file__).resolve().parents[1] / "arcpilot/handoff.py"),
            "next", "--project", "demo", "--board", "main", "继续"], encoding="utf8"))
        self.assertIn("RECONCILE", report["rules"])
        short = report["state"]
        self.assertEqual(short["batch"]["id"], b["id"])
        self.assertNotIn("before", short["batch"])
        self.assertEqual(short["batch"]["local_case"]["result"], "unknown")
        self.assertEqual(short["issues"], {"usb": "待查"})
        self.assertEqual(short["protected"], {"R1": "首路别动", "R3": "刚挪过"})
        self.assertEqual(handoff.read_board(*self.key, short["history_revision"]), s)
        self.page.online = True
        result = batches.reconcile(*self.key, b["id"], self.page)
        self.assertEqual(result["page"], "new")
        self.assertEqual(result["batch"]["remaining"], ["R3", "R4"])
        self.assertFalse(self.page.calls)

    def test_all_timeout_subsets_with_and_without_immediate_read(self):
        for mask in range(8):
            for online in (False, True):
                with self.subTest(mask=mask, online=online), tempfile.TemporaryDirectory() as tmp, \
                        patch.dict(os.environ, ARCPILOT_HOME=tmp):
                    initial = handoff.save(*self.key, 0, dict(
                        goal="两路采样", stage="schematic", page="p1", baseline=self.baseline,
                        zone="采样", reference="一", alignment="同列",
                        evidence=["requirements=任务", "selection=清单"]))
                    self.token = planning.build(initial, **self.spec)["plan_id"]
                    self.page = Page()
                    def apply(*args):
                        for i, (key, val) in enumerate(self.desired.items()):
                            if mask & (1 << i):
                                self.page.objects[key] = val
                        self.page.online = online
                        raise TimeoutError()
                    with patch.object(self.page, "apply", side_effect=apply) as write:
                        b = self.execute()
                        if not online:
                            self.assertTrue(handoff.unsettled(self.state()))
                            self.page.online = True
                            b = batches.reconcile(*self.key, b["id"], self.page)["batch"]
                        write.assert_called_once()
                    expected = {0: "not_written", 7: "applied_pending"}.get(mask, "partial")
                    self.assertEqual(b["phase"], expected)
                    self.assertEqual(b["remaining"], [k for i, k in enumerate(self.desired)
                                                      if not mask & (1 << i)])

    def test_pre_write_reader_lost(self):
        with patch.object(self.page, "read", side_effect=[self.page.objects, None]):
            b = self.execute()
        self.assertEqual(b["phase"], "unknown")
        self.assertFalse(self.page.calls)
        result = batches.reconcile(*self.key, b["id"], self.page)
        self.assertEqual(result["batch"]["phase"], "not_written")

    def test_changed_rule_during_retry(self):
        orig = planning.rule_version
        with patch.object(planning, "rule_version",
                          side_effect=lambda: "changed" if self.page.calls else orig()):
            b = self.execute()
        self.assertEqual(b["phase"], "plan_changed")
        self.assertEqual(len(self.page.calls), 1)
        self.assertEqual(b["remaining"], ["R3", "R4"])
