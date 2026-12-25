import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from arcpilot import guide, handoff, simulation


class SimTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        env = patch.dict(os.environ, ARCPILOT_HOME=d.name)
        env.start()
        self.addCleanup(env.stop)
        self.path = Path(d.name) / "仿真.json"
        self.case = dict(id="S1", model="RC ideal", conditions="1k 100n 550us",
                         criterion="error <1%", result="0.708%", artifact="rc.json",
                         status="pass")
        self.report = dict(project="p", board="b", page="pcb", baseline="rev1",
                           cases=[self.case])
        self.data = dict(stage="release", goal="ADC", page="pcb", baseline="rev1",
                         todo=["交付"], evidence=[k+"=file" for k in
                         ("pinmap", "geometry", "visual", "drc", "return", "bom")])

    def record(self, rev=0):
        self.path.write_text(json.dumps(self.report), encoding="utf8")
        return handoff.save("p", "b", rev, dict(self.data, sim_report=self.path))

    def test_release_after_drc(self):
        s = handoff.save("p", "b", 0, self.data)
        for task in ("继续", "准备发板", "导出生产文件", "下单前再看一下", "提交加工", "发加工", "导出 Gerber"):
            r = handoff.task_sheet(s, task)
            self.assertIn("sim", r["missing"])
            self.assertIn("SIM", r["rules"])
            self.assertFalse(r["can_write"])
        with self.assertRaises(ValueError):
            handoff.save("p", "b", 1, dict(evidence=["sim=pass"]))

    def test_accept_then_expire(self):
        s = self.record()
        self.assertFalse(handoff.task_sheet(s)["missing"])
        self.assertFalse(handoff.task_sheet(s)["evidence_verified"])
        self.assertEqual(len(s["evidence"]["sim"]["sha256"]), 64)
        for change in (dict(baseline="rev2"), dict(page="sch"), dict(constraint=["load=600mA"]),
                       dict(evidence=["requirements=new"]), dict(evidence=["bom=new"])):
            t = json.loads(json.dumps(s))
            handoff.update(t, change)
            self.assertIn("sim", handoff.task_sheet(t)["missing"])

    def test_bad_reports_are_atomic(self):
        self.record()
        for k in ("project", "board", "page", "baseline", "cases"):
            with patch.dict(self.report, {k: "other"}), self.assertRaises(ValueError):
                self.record(1)
        for cases in ([], [self.case]*2, [dict(self.case, status="unknown")],
                      [dict(self.case, criterion="")], [None], [dict(id="a", status="na")]):
            with patch.dict(self.report, cases=cases), self.assertRaises(ValueError):
                self.record(1)
        self.assertEqual(handoff.read_board("p","b")["revision"], 1)

    def test_open_or_failed_stays_visible(self):
        for i, status in enumerate(("fail", "pending")):
            self.report["cases"] = [self.case, dict(id="B", status=status, reason="follow-up",
                                                  **{k:v for k,v in self.case.items() if k not in ("id","status")})]
            s = self.record(i)
            self.assertIn("sim", handoff.task_sheet(s)["missing"])
            self.assertEqual(s["evidence"]["sim"]["open"], ["B"])
        self.report["cases"] = [self.case]
        with self.assertRaises(ValueError):
            self.record(2)
        self.report["cases"].append(dict(id="B", status="na", reason="no USB port", reviewer="owner"))
        self.assertFalse(handoff.task_sheet(self.record(2))["missing"])

    def test_guidance(self):
        for task in ("做一下仿真", "SPICE", "容差扫描"):
            self.assertIn("simulate", guide.infer(task))
        self.assertNotIn("simulate", guide.infer("先不做仿真"))
        self.assertIn("SIM-PLAN", guide.guide("画原理图")["rules"])

    def test_corners(self):
        early = simulation.rc(1000,100,1,10,500,1)
        self.assertEqual(len(early["corners"]), 5)
        self.assertAlmostEqual(early["worst_pct"], 1.1104, places=3)
        self.assertFalse(early["passed"])
        self.assertTrue(simulation.rc(1000,100,1,10,550,1)["passed"])
        self.assertAlmostEqual(simulation.rc(1000,100,0,0,100,40)["worst_pct"], 36.78794, places=4)
        for r in (0,-1,float("inf"),float("nan")):
            with self.assertRaises(ValueError):
                simulation.rc(r,100,1,10,500,1)
