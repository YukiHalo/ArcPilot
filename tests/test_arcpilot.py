import json
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from arcpilot.bend import plan, svg
from arcpilot.bridge import doctor


ROOT = Path(__file__).resolve().parents[1]


class TurnTests(unittest.TestCase):
    def test_exact_fit_and_pitch(self):
        bend = plan(5, "0.15", "0.15", "0.6", "1.35")
        self.assertEqual(bend["radii_um"], [600, 900, 1200, 1500, 1800])
        self.assertEqual(bend["spare_um"], 0)

    def test_short_channel(self):
        with self.assertRaisesRegex(ValueError, "short by 0.150 mm"):
            plan(5, 0.15, 0.15, 0.6, 1.2)

    def test_invalid_geometry(self):
        for args in [(0, 1, 1, 1, 5), (1, 2, 1, 1, 5), (2, 1, -1, 1, 5),
                     (2, 1, 0.0001, 1, 5), (2, "NaN", 1, 1, 5)]:
            with self.subTest(args=args), self.assertRaises(ValueError):
                plan(*args)

    def test_svg_geometry(self):
        preview = svg(plan(5, 0.15, 0.15, 0.6, 1.5))
        self.assertEqual(preview, (ROOT / "examples/bend.svg").read_text("utf-8"))
        paths = ET.fromstring(preview).findall(".//{*}path")
        self.assertEqual(len(paths), 5)
        for i, path in enumerate(paths):
            d = path.get("d").split()
            radius = 600 + 300 * i
            self.assertEqual(d[5:11], ["A", str(radius), str(radius), "0", "0", "0"])
            self.assertEqual((int(d[4]), int(d[2]) - radius), (3900, 1950))
            self.assertEqual((int(d[11]) - radius, int(d[12])), (3900, 1950))

    def test_preview_never_overwrites(self):
        with TemporaryDirectory() as folder:
            target = Path(folder) / "preview.svg"
            cmd = [sys.executable, "-B", "-m", "arcpilot", "bend", "--svg", str(target)]
            def run(*extra):
                return subprocess.run(cmd + list(extra), cwd=ROOT, capture_output=True).returncode
            self.assertEqual(run("--channel", "1.2"), 2)
            self.assertFalse(target.exists())
            self.assertEqual(run(), 0)
            target.write_text("keep", encoding="utf8")
            self.assertEqual(run(), 2)
            self.assertEqual(target.read_text("utf8"), "keep")


@patch.dict("os.environ", {"EDA_CLI": "test-editor"})
@patch("arcpilot.bridge.subprocess.run")
class DoctorTests(unittest.TestCase):
    def test_readiness(self, run):
        value = dict(connected=True, versionMatch=True, resultChannel=True)
        for key in [None, *value]:
            checks = value.copy()
            if key:
                checks[key] = False
            run.return_value.stdout = json.dumps(dict(ok=True, value=checks)).encode()
            self.assertEqual(doctor()["ready"], key is None)
            self.assertEqual(run.call_args.args[0], ["test-editor", "doctor"])

    def test_reject_invalid_reply(self, run):
        for bad in [b"bad", b"[]", b'{"ok":true,"value":{}}']:
            run.return_value.stdout = bad
            self.assertFalse(doctor()["ready"])

    def test_timeout(self, run):
        run.side_effect = subprocess.TimeoutExpired("test-editor", 15)
        self.assertEqual(doctor(), {"ready": False, "error": "CLI_TIMEOUT"})
