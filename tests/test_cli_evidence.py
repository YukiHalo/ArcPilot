import json
from pathlib import Path
import subprocess
import sys
import unittest

from arcpilot import cases, guide


class CliEvidenceTests(unittest.TestCase):
    def test_unverified_history_never_gets_a_tested_version(self):
        items = cases.load()
        self.assertEqual(len(items), 102)
        self.assertEqual({n for n, item in items.items()
                          if item["cli_check"]["version"]},
                         {3, 14, 16, 17, 19, 23, 35, 40, 79, 98})
        result = cases.search(items, "#82")[0]
        self.assertEqual(result["cli_check"]["status"], "待复测")
        self.assertIsNone(result["cli_check"]["version"])

    def test_live_observation_precedes_legacy_claim(self):
        items = cases.load()
        self.assertIn("没有明细", items[35]["title"])
        for n, term in [(16, "933"), (35, "CHECKFLOATPIN"), (40, "孤线"),
                        (98, "Name")]:
            with self.subTest(n=n):
                case = cases.search(items, str(n))[0]
                self.assertIn(term, case["summary"])
                self.assertEqual(case["cli_check"]["version"], "4.1.140")
        self.assertEqual(items[19]["cli_check"]["status"], "未复现")
        self.assertEqual(items[40]["cli_check"]["status"], "部分复现")
        self.assertEqual(cases.search(items, "CHECKFLOATPIN")[0]["id"], 35)

    def test_entrypoints_agree(self):
        refs = {r["id"]: r for r in guide.guide("画原理图")["required_cases"]}
        self.assertTrue({14, 16, 17, 35, 40, 79, 98} <= refs.keys())
        path = Path(guide.__file__)
        out = subprocess.check_output([sys.executable, "-B", "-I", "-X", "utf8",
                                       str(path), "--case", "35"])
        result = json.loads(out)
        self.assertEqual(result["cli_check"], refs[35]["cli_check"])
        self.assertEqual(result["summary"], refs[35]["summary"])
        self.assertTrue(result["title"].startswith("历史标题"))
        self.assertIn("只能在 GUI", result["detail"])

    def test_reject_unlinked_or_ambiguous_evidence(self):
        text = cases.CHECKS.read_text("utf8")
        for invalid in (text.replace("| #35 |", "| #98 |"),
                        text.replace("| #35 |", "| #999 |"),
                        text.replace("| #35 |", "| x |"),
                        text.replace("未复现", "通过")):
            with self.assertRaises(ValueError):
                cases.observations(invalid, cases.load())
