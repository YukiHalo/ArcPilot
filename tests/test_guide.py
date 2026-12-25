import json
import subprocess
import sys
import unittest
from pathlib import Path

from arcpilot.guide import guide

ROOT = Path(__file__).resolve().parents[1]


class GuideTests(unittest.TestCase):
    def test_editor_cleanup_on_exit(self):
        for task in ("画原理图", "布线", "验收"):
            rule = guide(task)["rules"]["BASE"]
            for term in ("无界面", "保存状态", "闲置测试窗口", "保留用户窗口"):
                self.assertIn(term, rule)

    def test_adjustable_outline_is_recalled(self):
        for request in ("做个圆板", "放置矩形板框", "这里加个R角", "这个板子倒圆角",
                        "异形板", "电路板要圆形的", "继续布线"):
            with self.subTest(request=request):
                rule = guide(request)["rules"]["PCB-OUTLINE"]
                for term in ("原生矩形", "圆形", "可调", "异形", "保存重开"):
                    self.assertIn(term, rule)
        self.assertNotIn("pcb", guide("原理图的图框是矩形")["actions"])

    def test_fixed_means_agent_protection(self):
        for task in ("固定排针", "这个接口我刚手动调过", "这种锁定不行的",
                     "板框固定", "继续布线", "解除器件锁定"):
            with self.subTest(task=task):
                r = guide(task)
                rule = r["rules"]["PCB-LOCK"]
                for term in ("--protect", "不加编辑器锁", "保留用户已有锁", "最新位置"):
                    self.assertIn(term, rule)
                self.assertFalse(r["can_write"])
        for task in ("锁定预算", "锁定芯片选型", "不要固定排针", "手动调整原理图"):
            self.assertNotIn("pcb", guide(task)["actions"])

    def test_stage_change_brings_layout_and_two_reviews(self):
        r = guide("方案定了，画两路采样")
        self.assertIn("schematic", r["actions"])
        for key in ("SCH-ZONE", "SCH-REPEAT", "SCH-VISUAL", "SCH-NET"):
            self.assertTrue(r["rules"][key])
        self.assertFalse(r["can_write"])

    def test_annotated_net_labels_follow_the_action(self):
        for task in ("画两路采样", "给电阻加用途注释", "每个零件单独加网络"):
            with self.subTest(task=task):
                r = guide(task)
                self.assertIn("独立网标", r["rules"]["SCH-PORT"])
                self.assertIn("已有页", r["rules"]["SCH-PORT"])
                self.assertIn("用途", r["rules"]["SCH-NOTE"])
                self.assertIn("单脚网", r["rules"]["SCH-NET"])
                self.assertFalse(r["can_write"])
        for task in ("换料", "检查网表"):
            self.assertIn("SCH-NOTE", guide(task)["rules"])
        for task in ("只算成本，原理图先不动", "改代码注释", "整理 PCB 丝印"):
            self.assertNotIn("SCH-PORT", guide(task)["rules"])

    def test_whole_board_from_an_ordinary_brief(self):
        r = guide("新建一个工程，从原理图到 PCB 完整做一遍")
        self.assertTrue({"BOARD", "PCB-LOCK", "SCH-ZONE"} <= r["rules"].keys())
        for phrase in ("做一块双通道采样小板，物料每块 15 元以内",
                       "新建测试工程，每片不超过 20 元", "设计一块板，单板物料上限 10 元"):
            r = guide(phrase)
            self.assertTrue({"BOARD", "GOAL", "COST", "BATCH"} <= r["rules"].keys())
            self.assertFalse(r["can_write"])
        self.assertNotIn("pcb", guide("PCB 先不动，只看原理图布局")["actions"])
        self.assertNotIn("BOARD", guide("不用新建工程")["rules"])

    def test_acceptance_language(self):
        for phrase in ("跑 DRC", "验收一下", "复核这块板"):
            self.assertIn("review", guide(phrase)["actions"])
        self.assertNotIn("review", guide("先不要验收")["actions"])
        self.assertNotIn("review", guide("只看成本，暂不跑 DRC")["actions"])

    def test_compare_without_editor(self):
        for phrase in ("只比较两种电源方案", "调研电源方案，别画原理图", "只算成本，不要动 PCB", "只看看PCB成本"):
            with self.subTest(phrase=phrase):
                r = guide(phrase)
                self.assertIn("research", r["actions"])
                self.assertNotIn("schematic", r["actions"])
                self.assertNotIn("pcb", r["actions"])
                self.assertFalse(r["can_write"])
                self.assertIn("COST", r["rules"])

    def test_replacement_after_layout_recalls_matching(self):
        r = guide("PCB 布线后换料，换个封装")
        self.assertTrue({"parts", "pcb"}.issubset(r["actions"]))
        self.assertIn("PART-PINS", r["rules"])
        self.assertIn("PCB-RETURN", r["rules"])
        self.assertIn("SCH-NET", r["rules"])

    def test_intake_only_is_not_creating_a_board(self):
        self.assertEqual(guide("我想做个两路信号采样器，先帮我整理需求")["required_cases"], [])
        for task in ("新建一个工程", "工程改名", "批量放件"):
            self.assertIn(73, [c["id"] for c in guide(task)["required_cases"]])

    def test_every_action_has_checks(self):
        for name in ("intake", "research", "parts", "schematic", "pcb", "review", "release", "bench"):
            self.assertTrue(guide("", [name])["rules"])
        for phrase in ("只改丝印", "把三根线捋顺一点"):
            self.assertIn("PCB-RETURN", guide(phrase)["rules"])
        self.assertIn("BOARD", guide("帮我做个采集板")["rules"])

    def test_constraints_in_natural_speech(self):
        for phrase in ("想比一下两颗供电芯片的成本，PCB 先不动",
                       "想做一块四路采集板，先看看哪款 ADC 便宜，原理图暂不画",
                       "先不要改 PCB 只比较成本", "只看预算，PCB 不要改"):
            with self.subTest(task=phrase):
                r = guide(phrase)
                self.assertIn("research", r["actions"])
                self.assertNotIn("BASE", r["rules"])
        r = guide("第一路我刚挪好了，照着把第二路第三路排齐，别动第一路")
        self.assertIn("SCH-REPEAT", r["rules"])
        self.assertNotIn("pcb", guide("画原理图，PCB 先不动")["actions"])

    def test_unclear_or_prohibited(self):
        for phrase in ("继续", "好了", "先不要画原理图", "不要布线"):
            self.assertEqual(guide(phrase)["actions"], [])
            self.assertFalse(guide(phrase)["can_write"])

    def test_explicit_action_and_no_permission(self):
        r = guide("继续", ["schematic", "research"])
        self.assertIn("SCH-VISUAL", r["rules"])
        self.assertIn("COST", r["rules"])
        self.assertFalse(r["can_write"])
        with self.assertRaises(ValueError):
            guide("", ["other"])

    def test_standalone_entry_matches_module(self):
        cmd = [sys.executable, "-B", "-X", "utf8"]
        args = ["方案定了，画两路采样"]
        standalone = subprocess.check_output(cmd + ["-I", str(ROOT / "arcpilot/guide.py"), *args],
                                             cwd=ROOT / "tests")
        module = subprocess.check_output(cmd + ["-m", "arcpilot", "guide", *args], cwd=ROOT)
        self.assertEqual(json.loads(standalone), json.loads(module))
