import json
import subprocess
import sys
import unittest
from pathlib import Path

from arcpilot import cases, guide


class SearchTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.book = cases.load()

    def test_regression_tasks(self):
        for text, n in (("端口名消失", 98), ("线宽变化后泪滴丢失", 99),
                        ("叠层保存后回退", 100), ("差分线下方参考地开口", 101),
                        ("地孔对齐切断电源", 102), ("网表显示连上了，线没碰到引脚", 40),
                        ("挪地过孔以后电源断了", 102), ("写入超时怎么办", 4)):
            with self.subTest(text=text):
                self.assertEqual(cases.search(self.book, text)[0]["id"], n)

    def test_independent_field_queries(self):
        for text, expected in (
            ("原理图上网络端口的字压到导线上了，怎么把字挪开？", 98),
            ("刚才往板子上写东西超时了，能直接再跑一遍吗？", 4),
            ("PCB 改了几段走线，焊盘旁边的泪滴怎么没了？", 99),
            ("挪了几个过孔，电源这边怎么突然多了飞线？", 102),
            ("四层板的叠层我明明设好了，关掉再打开又变回去了。", 100),
            ("供应商料号跟元件属性对不上，换个封装名字能消掉这个警告吗？", 56),
        ):
            with self.subTest(text=text):
                self.assertEqual(cases.search(self.book, text)[0]["id"], expected)
                results = guide.guide(text)
                self.assertIn(expected, [r["id"] for r in results["required_cases"]])
                self.assertFalse(results["can_write"])

    def test_field_reports(self):
        for text, n in (("过孔改完保存了，为什么重开又变回去了？", 82),
                        ("刚重新铺完铜，怎么有几颗地孔没接上地？", 89),
                        ("原理图网标看着贴在线上，导出网表怎么没连上？", 40),
                        ("器件属性与供应商编号不匹配，这个警告怎么处理？", 56),
                        ("脚本超时了，刚才那批元件有没有放进去，能直接重试吗？", 4)):
            with self.subTest(text=text):
                self.assertEqual(cases.search(self.book, text)[0]["id"], n)
                self.assertIn(n, [x["id"] for x in guide.guide(text)["required_cases"]])
        self.assertEqual(cases.search(self.book, "供应商编号")[0]["id"], 56)
        self.assertIn(16, [r["id"] for r in cases.search(self.book, "网标没连上")])
        self.assertFalse(guide.guide("脚本超时了")["can_write"])

    def test_api_and_number(self):
        for text in ("eda.pcb_PrimitiveArc", "getCurrentRenderedAreaImage", "sch_Drc.check"):
            found = cases.search(self.book, text)
            self.assertTrue(found)
            for item in found:
                row = self.book[item["id"]]
                self.assertIn(text.removeprefix("eda.").lower(),
                              (row["title"] + row["detail"]).lower())
        for n in range(1, 103):
            self.assertEqual(cases.search(self.book, f"#{n}")[0]["id"], n)
        self.assertEqual(cases.search(self.book, "㊵")[0]["id"], 40)

    def test_unrelated_and_empty(self):
        for text in ("无关水果榴莲", "sch_Fictional.getNever", "#999"):
            self.assertEqual(cases.search(self.book, text), [])
        with self.assertRaises(ValueError):
            cases.search(self.book, "  ")

    def test_search_does_not_drop_required_rules(self):
        result = guide.guide("把地孔对齐，不能切断电源")
        self.assertIn("PCB-RETURN", result["rules"])
        self.assertTrue(set(guide.REQUIRED["pcb"]) <= {r["id"] for r in result["required_cases"]})
        task = guide.guide("只比较两种电源方案")
        self.assertNotIn("BASE", task["rules"])

    def test_clean_cli_response(self):
        args = [sys.executable, "-B", "-X", "utf8", "-m", "arcpilot", "guide", "--search"]
        r = subprocess.run(args + ["叠层保存后回退"], capture_output=True,
                           cwd=Path(__file__).resolve().parents[1], check=True)
        response = json.loads(r.stdout)
        self.assertEqual(response["matches"][0]["id"], 100)
        self.assertFalse(response["can_write"])
