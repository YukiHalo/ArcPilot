import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from arcpilot.pcb_diff import audit


def row(kind, identifier, **body):
    return json.dumps(dict(type=kind, id=identifier)) + "||" + json.dumps(body) + "|\n"


class RelayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.header = row("DOCHEAD", None, docType="PCB", uuid="page")
        self.label = row("ATTR", "label", parentId="jack", key="Designator", value="J1")
        self.jack = row("COMPONENT", "jack", x=5, y=9, angle=90, locked=False)
        self.old = row("COMPONENT", "jack", x=2, y=3, angle=0, locked=True)
        self.arc = row("ARC", "arc", netName="A", layerId=1,
                       startX=1, startY=2, endX=2, endY=3, angle=45)
        self.human = self.write("human", self.header + self.jack + self.label)
        self.first = self.write("first", self.header + self.old + self.label + self.arc)

    def write(self, name, text):
        path = self.root / name
        path.write_text(text, encoding="utf-8")
        return path

    def final(self, records):
        return audit(self.first, self.human, self.write("last", self.header + records))

    def test_edits_and_removals_separate_from_new_route(self):
        out = self.final(self.label + self.jack + row("VIA", "ground", netName="GND"))
        self.assertEqual(out["added"], {"VIA": 1})
        self.assertEqual(out["review"], [])
        arc, part = out["manual"]
        self.assertEqual((arc["action"], arc["net"]), ("remove", "A"))
        self.assertEqual(part["ref"], "J1")
        self.assertFalse(part["after"]["locked"])
        self.assertEqual(part["fields"], ["angle", "locked", "x", "y"])

    def test_moved_part_and_deleted_arc_restored(self):
        result = audit(self.first, self.human, self.first)
        self.assertEqual([r["id"] for r in result["review"]], ["arc", "jack"])

    def test_only_silkscreen_was_changed(self):
        changed = self.write("edited", self.header + self.jack +
                             row("ATTR", "label", parentId="jack", key="Designator",
                                 value="J1", x=8, y=2, locked=True))
        out = audit(self.human, changed, self.human)
        self.assertEqual(out["manual"][0]["ref"], "J1")
        self.assertEqual(out["review"][0]["reason"], "manual object touched")

    def test_reissued_id_and_reversed_geometry(self):
        a = row("ARC", "new", netName="A", layerId=1,
                startX=2, startY=3, endX=1, endY=2, angle=-45)
        result = self.final(self.jack + self.label + a)
        self.assertEqual(result["review"][0]["reason"], "removed geometry repeated")
        self.assertFalse(self.final(self.jack + self.label + a.replace("-45", "45"))["review"])

    def test_existing_track_and_new_lock(self):
        out = audit(self.first, self.first,
                    self.write("last", self.human.read_text(encoding="utf-8") +
                               row("VIA", "new", locked=True)))
        self.assertEqual({r["reason"] for r in out["review"]},
                         {"existing object changed", "new editor lock"})

    def test_ambiguous_or_wrong_snapshot(self):
        src = self.human.read_text(encoding="utf-8")
        for text in ("", self.header, src + self.header, src + self.jack, src + self.label,
                     src.replace("page", "wrong"), src.replace("PCB", "SCH"),
                     src.replace('"x": 5', '"x": 5, "x": 7'), src.replace("5", "NaN")):
            with self.subTest(text=text), self.assertRaises(ValueError):
                audit(self.first, self.write("bad", text))

    def test_cli_exit_status(self):
        for paths, expected in (((self.first, self.human), 0),
                                ((self.first, self.human, self.first), 1),
                                ((self.first, self.write("bad", "{}")), 2)):
            cmd = [sys.executable, "-B", "-X", "utf8", "-m", "arcpilot.pcb_diff", *paths]
            run = subprocess.run(cmd, capture_output=True)
            self.assertEqual(run.returncode, expected, run.stderr)
            if expected != 2:
                self.assertEqual(len(json.loads(run.stdout)["manual"]), 2)
