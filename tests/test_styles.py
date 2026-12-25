import json
import os
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from arcpilot import styles
from arcpilot.style_card import render

ROOT = Path(__file__).resolve().parents[1]
SILK = ROOT / "examples/silk.json"


class StyleTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.local = self.home / "style.json"
        self.file = self.home / "shared.json"
        self.svg = self.home / "preview.svg"

    def cli(self, *args, error=False):
        proc = subprocess.run(
            [sys.executable, "-B", "-X", "utf8", "-m", "arcpilot", "style", *args],
            cwd=ROOT, env=dict(os.environ, ARCPILOT_HOME=str(self.home)),
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(proc.returncode, 2 if error else 0, proc.stderr)
        if not error:
            return json.loads(proc.stdout)

    def test_trial_and_selective_adoption(self):
        self.assertEqual(self.cli("show")["preferences"], {})
        self.assertFalse(self.local.exists())
        self.local.write_text(styles.encode({"turns": "45", "silk": "minimal"}), "utf8")
        before = self.local.read_bytes()
        trial = self.cli("preview", SILK, "--only", "turns", "vias", "--svg", self.svg)
        self.assertEqual(trial["changes"]["turns"], {"from": "45", "to": "arc"})
        self.assertEqual(trial["preferences"]["silk"], "minimal")
        self.assertEqual(before, self.local.read_bytes())
        self.assertEqual(self.svg.read_text("utf8"), render({"turns": "arc", "vias": "aligned"}))
        self.cli("preview", SILK, "--svg", self.svg, error=True)
        self.cli("apply", SILK, "--only", "turns")
        self.assertEqual(styles.load(self.local), {"turns": "arc", "silk": "minimal"})
        self.cli("reset", "--only", "turns")
        self.assertEqual(styles.load(self.local), {"silk": "minimal"})
        self.cli("reset")
        self.assertFalse(self.local.exists())

    def test_share_allowlist_and_no_clobber(self):
        self.cli("apply", SILK)
        self.cli("export", self.file, "--only", "turns", "vias")
        expected = {"version": 1, "preferences": {"turns": "arc", "vias": "aligned"}}
        self.assertEqual(json.loads(self.file.read_bytes()), expected)
        self.cli("export", self.file, error=True)
        self.assertEqual(json.loads(self.file.read_bytes()), expected)
        self.cli("apply", self.file, "--only", "silk", error=True)
        self.assertEqual(styles.load(self.local), styles.load(SILK))

    def test_reject_untrusted_fields_and_malformed_data(self):
        for prefs in ({"gap": 0.1}, {"net": "GND"}, {"turns": "run command"},
                      {"turns": ["arc"]}, {}, {"vias": "aligned", "script": "run"}):
            with self.subTest(prefs=prefs), self.assertRaises(ValueError):
                self.file.write_text(styles.encode(prefs), "utf8")
                styles.load(self.file)
        for raw in (b'{"version":1,"preferences":{"turns":"arc","turns":"45"}}',
                    b'{"version":true,"preferences":{"turns":"arc"}}',
                    b'{"version":2,"preferences":{"turns":"arc"}}',
                    b'{"version":1,"preferences":{"turns":"arc"},"author":"me"}',
                    b' ' * 8193, b'[[[', b'\xff'):
            with self.subTest(raw=raw[:40]), self.assertRaises(ValueError):
                self.file.write_bytes(raw)
                styles.load(self.file)
        self.cli("apply", self.file, error=True)
        self.assertFalse(self.local.exists())

    def test_invalid_local_config_is_preserved(self):
        self.local.write_bytes(b'broken')
        self.cli("apply", SILK, error=True)
        self.assertEqual(self.local.read_bytes(), b'broken')

    def test_interrupted_save_keeps_original(self):
        self.local.write_bytes(b'original')
        with patch.object(Path, "replace", side_effect=OSError), self.assertRaises(OSError):
            styles.save_local(self.local, {"turns": "arc"})
        self.assertEqual(self.local.read_bytes(), b'original')
        self.assertEqual(list(self.home.iterdir()), [self.local])

    def test_preview_matches_example_and_varies(self):
        card = render(styles.load(SILK))
        self.assertEqual(card, SILK.with_suffix(".svg").read_text("utf8"))
        self.assertEqual(len(ET.fromstring(card).findall(".//{*}circle")), 12)
        alt = render({"turns": "45", "vias": "local", "edge_vias": "local", "power": "chamfer"})
        ET.fromstring(alt)
        for preview, expected in ((card, 5), (alt, 0)):
            paths = ET.fromstring(preview).findall(".//{*}path")
            self.assertEqual(sum(" A" in p.get("d") for p in paths), expected)
        self.assertIn("turns=45", alt)
