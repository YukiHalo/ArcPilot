"""Exercise the guarded two-pass adapter without starting an editor."""
import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from arcpilot import handoff, sampling


class Trial(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(os.environ, ARCPILOT_HOME=temp.name)
        env.start()
        self.addCleanup(env.stop)
        verifier = patch.object(sampling, "check", return_value={})
        self.verifier = verifier.start()
        self.addCleanup(verifier.stop)
        self.lab = Mock(project="demo", page="sheet")
        self.source = '{"type":"CANVAS"}||{}|'
        self.objects = {"objects": [], "wires": []}
        self.lab.inspect.side_effect = self.read
        self.lab.call.side_effect = self.call
        self.drawn = []
        self.stall = False
        sampling.setup(self.lab, "Board1")

    def read(self, **kwargs):
        return dict(source=self.source, baseline=sampling.token(self.source),
                    objects=self.objects, drc=dict(strict=True, errors=[]), net=dict(components={}))

    def call(self, mode, **args):
        if mode != "draw":
            return {"read": self.source, "objects": self.objects}[mode]
        self.assertEqual(args["before"], self.source)
        self.drawn.append(args["group"])
        if self.stall:
            raise TimeoutError
        self.source += '\n{"type":"RECT"}||{}|'
        for p in args["parts"]:
            self.objects["objects"].extend([dict(type="part", ref=p["ref"]),
                                            dict(type="netport"), dict(type="netflag")])
            self.objects["wires"].extend([[], []])
        return args["group"]

    def plan(self, g="A", expected=None):
        return sampling.execute(self.lab, "Board1", g, expected)

    def test_two_separate_reviews(self):
        key = self.plan()["preview"]
        self.assertFalse(self.drawn)
        a = self.plan("A", key)
        with self.assertRaises(ValueError):
            self.plan("B")
        with self.assertRaises(ValueError):
            sampling.setup(self.lab, "Board1", "stale")
        s = sampling.setup(self.lab, "Board1", a["baseline"])
        self.assertEqual(set(s["protected"]), {"J1", "R1", "C1", "J2"})
        self.plan("B", self.plan("B")["preview"])
        self.assertEqual(self.drawn, ["A", "B"])

    def test_stale_source_and_preview(self):
        key = self.plan()["preview"]
        with self.assertRaisesRegex(ValueError, "stale"):
            self.plan("A", key + "a")
        self.source += "\n"
        with self.assertRaises(ValueError):
            self.plan("A", key)
        self.assertFalse(self.drawn)

    def test_timeout_prevents_replay(self):
        key = self.plan()["preview"]
        self.stall = True
        with self.assertRaises(TimeoutError):
            self.plan("A", key)
        s = handoff.read_board("demo", "Board1")
        self.assertIn("recover", handoff.task_sheet(s)["actions"])
        with self.assertRaisesRegex(ValueError, "pending"):
            self.plan("A", key)
        self.assertEqual(self.drawn, ["A"])

    def test_nonblank_sheet(self):
        self.objects["wires"].append([])
        with self.assertRaises(ValueError):
            self.plan()
        with self.assertRaises(ValueError):
            sampling.setup(self.lab, "Board1")

    def test_session_guard(self):
        lab = sampling.Lab("s", "project", "page")
        good = dict(sessionId="s", status="alive", origin="cli", headless=True, mode="OFFLINE")
        with patch.object(sampling, "cli", return_value=[good]):
            lab.guard()
        for delta in (dict(sessionId="x"), dict(status="closed"), dict(headless=False),
                      dict(origin="gui"), dict(mode="ONLINE")):
            with patch.object(sampling, "cli", return_value=[good | delta]):
                with self.assertRaises(ValueError):
                    lab.guard()

    def test_read_race(self):
        lab = sampling.Lab("s", "p", "page")
        with patch.object(lab, "call", side_effect=["a", "b", "c", "d"]):
            with self.assertRaisesRegex(ValueError, "settled"):
                lab.inspect()
        with patch.object(lab, "call", side_effect=["a", "a", {}, {}, {"projectId": "p"}, "b"]):
            with self.assertRaisesRegex(ValueError, "unstable"):
                lab.inspect()

    def test_discard_mixed_observation_only(self):
        lab = sampling.Lab("s", "p", "page")
        reads = ["a", "a", {"bad": 1}, {}, {"projectId": "p"}, "b",
                 "b", "b", {"new": 1}, {}, {"projectId": "p"}, "b"]
        with patch.object(lab, "call", side_effect=reads) as call:
            self.assertEqual(lab.inspect(retry_read=True)["objects"], {"new": 1})
            self.assertNotIn("draw", [a.args[0] for a in call.call_args_list])

    def test_independent_recovery(self):
        self.stall = True
        with self.assertRaises(TimeoutError):
            self.plan("A", self.plan()["preview"])
        with self.assertRaisesRegex(ValueError, "incomplete"):
            sampling.reconcile(self.lab, "Board1", self.read()["baseline"])
        self.source += "changed"
        observed = self.read()
        observed["objects"]["wires"] = [[]] * 8
        observed["net"]["components"] = dict.fromkeys("abcd")
        self.lab.inspect.side_effect = None
        self.lab.inspect.return_value = observed
        s = sampling.reconcile(self.lab, "Board1", observed["baseline"])
        self.assertEqual(s["trial"]["phase"], "observed")
        self.assertEqual(self.drawn, ["A"])

    def test_review_requires_more_than_native_drc(self):
        a = self.plan("A", self.plan()["preview"])
        self.verifier.return_value = {"visual": ["OUT_A"]}
        with self.assertRaisesRegex(ValueError, "OUT_A"):
            sampling.setup(self.lab, "Board1", a["baseline"])
        with self.assertRaises(ValueError):
            self.plan("B")
        self.assertEqual(self.drawn, ["A"])
