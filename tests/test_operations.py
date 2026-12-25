"""Exercise short instructions against the complete guide and altered evidence."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from arcpilot import cases, guide, manual, operations

ROOT = Path(__file__).resolve().parents[1]


class OperationsTests(unittest.TestCase):
    def setUp(self):
        self.records = cases.load()

    def test_archive_coverage(self):
        index = operations.compile_rows(self.records)
        ids = [n for row in index["rows"] for n in row["cases"]]
        self.assertCountEqual(ids, list(self.records))
        self.assertFalse(index["review"])
        self.assertLess(len(index["rows"]), len(ids) // 2)

    def test_condensed_rules_triggers_and_evidence(self):
        candidate = manual.compile_index()
        for action in guide.PATTERNS:
            for task in ("", "只看价格，先不动原理图", "端口文字被挡", "超时",
                         "调整过孔后地铜没连", "线宽变化后泪滴丢失", "不布线", "先别改"):
                full = guide.guide(task, [action])
                short = operations.shorten(full)
                self.assertEqual({k: short[k] for k in full if k != "required_cases"},
                                 {k: v for k, v in full.items() if k != "required_cases"})
                expected = [p["id"] for p in full["required_cases"]]
                self.assertCountEqual([n for row in short["checks"] for n in row["cases"]], expected)
                self.assertCountEqual([n for ids in short["evidence"].values() for n in ids], expected)
                for n in expected:
                    obs = self.records[n]["cli_check"]
                    label = ((obs["version"] or "") + " " + obs["status"]).strip()
                    self.assertIn(n, short["evidence"][label])
                indexed = manual.lookup(candidate, full["actions"], task)
                checks = operations.condense(indexed["required_cases"], candidate["operations"])
                self.assertEqual(checks["checks"], short["checks"])

    def test_redirect_folded_without_losing_ids(self):
        r = operations.shorten(guide.guide("写入超时"))
        self.assertEqual(len(r["checks"]), 1)
        self.assertEqual(r["checks"][0]["cases"], [4, 9, 30])

    def test_conflicting_grid_versions(self):
        refs = cases.pointers(self.records, [16, 37, 41])
        short = operations.condense(refs, operations.compile_rows(self.records))
        self.assertEqual(short["evidence"]["4.1.140 未复现"], [16])
        self.assertEqual(short["evidence"]["待复测"], [37, 41])
        self.assertIn("未复现", short["checks"][0]["check"])
        self.assertIn("回读", short["checks"][0]["check"])

    def test_changed_evidence_disables_just_its_row(self):
        self.records[16]["summary"] = "新版本结果相反，重新验证"
        book = operations.compile_rows(self.records)
        self.assertEqual(len(book["review"]), 1)
        out = operations.condense(cases.pointers(self.records, [4, 16, 41]), book)
        self.assertEqual(len(out["checks"]), 3)
        self.assertEqual(out["checks"][1]["check"], self.records[16]["summary"])
        self.assertTrue(out["checks"][1]["review"])
        self.assertNotIn("review", out["checks"][0])

    def test_similar_text_cannot_cancel_a_new_exception(self):
        for n in [103, 104, 105, 106, 107]:
            self.records[n] = dict(copy.deepcopy(self.records[4]), id=n)
        self.records[105]["summary"] += " 例外情况需要另查。"
        self.records[106]["cli_check"]["status"] = "行为变化"
        self.records[107]["detail"] += " 只适用于旧版本"
        audit = operations.audit(self.records)
        self.assertEqual(len(audit["review"]), 5)
        self.assertIn(4, audit["review"][0]["compare"])
        rows = operations.condense(cases.pointers(self.records, [103, 104, 105, 106, 107]),
                                   operations.compile_rows(self.records))["checks"]
        self.assertEqual([r["cases"] for r in rows], [[103, 104], [105], [106], [107]])
        self.assertTrue(all(r["review"] for r in rows))

    def test_unknown_or_duplicate_links_fail(self):
        with TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.md"
            for bad in ["1 1", "1000", "1 2 |\n| b | c | 2 3"]:
                path.write_text("| a | b | " + bad + " |", "utf8")
                with patch.object(operations, "BOOK", path), self.assertRaises(ValueError):
                    operations.compile_rows(self.records)

    def test_standalone_guide_no_project_needed(self):
        with TemporaryDirectory() as tmp:
            def call(*args):
                cmd = [sys.executable, "-B", "-X", "utf8", "-I",
                       str(ROOT / "arcpilot/guide.py"), *args]
                return json.loads(subprocess.check_output(
                    cmd, cwd=tmp, env=dict(os.environ, ARCPILOT_HOME=tmp), encoding="utf8"))
            self.assertFalse(call("--review")["review"])
            first = call("--brief", "继续画原理图，端口字被挡，写入超时")
            self.assertIn("RECONCILE", first["rules"])
            self.assertIn("SCH-PORT", first["rules"])
            self.assertIn(98, first["evidence"]["4.1.140 已复现"])
            self.assertFalse(first["can_write"])
            self.assertEqual(call("--brief", "--search", "#30")["checks"][0]["cases"], [30])
            self.assertEqual(call("--case", "30")["redirect"]["id"], 4)
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_archive_growth_does_not_inflate_active_handbook(self):
        from datetime import datetime, timezone
        text = {"cases.md": "历史\n"*3000, "cli-validation.md": "证据"*40000, "rules.md": "清单"}
        self.assertFalse(manual.triggers(text, datetime.now(timezone.utc)))
        text["operations.md"] = "x\n"*1501
        self.assertIn("lines", manual.triggers(text, datetime.now(timezone.utc)))

    def test_short_plan_keeps_hard_blocks_and_id(self):
        with TemporaryDirectory() as tmp:
            def call(cmd, *args, expected=0):
                cli = [sys.executable, "-B", "-X", "utf8", "-m", "arcpilot", cmd,
                       "--project", "demo", "--board", "main", *args]
                r = subprocess.run(cli, cwd=ROOT, env=dict(os.environ, ARCPILOT_HOME=tmp),
                                   capture_output=True, encoding="utf8")
                self.assertEqual(r.returncode, expected, r.stderr)
                return json.loads(r.stdout)
            call("checkpoint", "--rev", "0", "--stage", "schematic", "--goal", "两路采样",
                 "--protect", "R1=第一路别动", "--todo", "端口名被挡")
            short = call("next", "--brief", "继续")
            self.assertEqual(short["state"], call("next")["state"])
            self.assertIn("SCH-LABEL", short["rules"])
            args = ["--rev", "1", "--page", "p1", "--baseline", "a",
                    "--op", "draw", "--target", "R1", "--intent", "补采样"]
            full = call("plan", *args, expected=1)
            reduced = call("plan", "--brief", *args, expected=1)
            for name in ("plan_id", "blocked", "rules", "simulation", "state", "can_write"):
                self.assertEqual(full[name], reduced[name])
            self.assertEqual(reduced["blocked"]["protected"], {"R1": "第一路别动"})
            self.assertFalse(reduced["simulation"])
