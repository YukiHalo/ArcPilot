import re
import unittest
from arcpilot import cases, guide
from tools.import_cases import snapshot


class CaseTests(unittest.TestCase):
    def test_stable_keys_and_links(self):
        records = cases.load()
        self.assertEqual(len(records), 102)
        self.assertEqual(sum(r["silent"] for r in records.values()), 64)
        book = cases.BOOK.read_text("utf8")
        for n, item in records.items():
            self.assertEqual(cases.number(item["original"]), n)
            self.assertEqual(book.count(f'<a name="pit-{n}">'), 1)
        for ref in re.findall(r"\]\(#pit-(\d+)\)", book):
            self.assertIn(int(ref), records)
        self.assertEqual(snapshot(book), book)

    def test_missing_repeated_and_invalid(self):
        book = cases.BOOK.read_text("utf8")
        for old, new in (("### #101 ", "### #102 "), ("### #101 ", "### #103 "),
                         ("### #101 ", "### 誤 "), ("> 摘要：", "> ？")):
            with self.subTest(old=old), self.assertRaises(ValueError):
                cases.parse(book.replace(old, new, 1))
        with self.assertRaisesRegex(ValueError, "missing case"):
            cases.pointers(cases.load(), [1000])

    def test_case_numbers(self):
        for value in ("㊵", "#40", "40"):
            self.assertEqual(cases.number(value), 40)
        with self.assertRaises(ValueError):
            cases.number("../etc")

    def test_action_cases_not_lost_to_ranking(self):
        self.assertEqual(guide.REQUIRED.keys(), guide.PATTERNS.keys())
        for action, ids in guide.REQUIRED.items():
            items = guide.guide("", [action])["required_cases"]
            self.assertEqual([x["id"] for x in items], sorted(ids))
        for phrase, must in (("画两路采样", {40, 79, 98}), ("整理过孔", {99, 101, 102})):
            refs = {x["id"] for x in guide.guide(phrase)["required_cases"]}
            self.assertTrue(must <= refs)
        self.assertEqual(guide.guide("只比较两种电源方案")["required_cases"][0]["id"], 58)
