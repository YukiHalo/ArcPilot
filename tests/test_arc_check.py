import unittest
from arcpilot.arc_check import audit, inspect_bundle
from arcpilot.arc_lab import fixture, seven
from arcpilot.coupon import prepare


def sample(g="D", routed=True):
    paths = seven() if g == "D" else fixture(g)
    scene = dict(PAD=[], LINE=[], ARC=[], POUR=[dict(netName="GND", layerId=2)], POURED=[{}])
    for x, y in [(100, 90), (100, 910), (2300, 90), (2300, 910), (1200, 590.9449), (1200, 769.0551)]:
        scene["PAD"].append(dict(centerX=x, centerY=y, layerId=12, locked=True, netName="GND",
                                 defaultPad=dict(padType="ELLIPSE", width=60, height=60)))
    for name, path in paths.items():
        for x, y in [path[0][:2], path[-1][2:4]]:
            scene["PAD"].append(dict(centerX=x, centerY=y, netName=name, layerId=1, locked=True))
        if routed:
            for x, y, u, v, a in path:
                scene["ARC" if a else "LINE"].append(dict(
                    startX=x, startY=y, endX=u, endY=v, netName=name, angle=a,
                    layerId=1, width=7.0866 if g=="D" else 10))
    return scene


class Audit(unittest.TestCase):
    def test_readback(self):
        for g in "ABCD":
            scene = sample(g)
            for kind in ["ARC", "LINE"]:
                scene[kind].reverse()
                for seg in scene[kind][::2]:
                    for coord in "XY":
                        a, b = "start"+coord, "end"+coord
                        seg[a], seg[b] = seg[b], seg[a]
                    seg["angle"] *= -1
            report = inspect_bundle(scene, g)
            self.assertLess(report["center_error_um"], .01)
            self.assertLess(report["join_error_deg"], .0001)
            self.assertEqual(report["arcs"], 28 if g=="D" else 20)

    def test_gap_and_fork(self):
        for delta in (-.0001, 1):
            s = sample()
            s["LINE"][0]["endY"] += delta
            with self.assertRaisesRegex(ValueError, "disconnected"):
                inspect_bundle(s, "D")
        s = sample()
        s["ARC"].append(s["ARC"][0].copy())
        with self.assertRaisesRegex(ValueError, "forked"):
            inspect_bundle(s, "D")

    def test_wrong_sweep_layer_width_net(self):
        for key, value in dict(angle=-60, layerId=2, width=7.2, netName="D7").items():
            s = sample()
            s["ARC"][0][key] = value
            with self.assertRaises(ValueError):
                inspect_bundle(s, "D")

    def test_connected_but_jagged(self):
        s = sample("A")
        s["LINE"][0]["endY"] += 1
        s["ARC"][0]["startY"] += 1
        with self.assertRaises(ValueError):
            inspect_bundle(s, "A")

    def test_misaligned_lane(self):
        s = sample()
        for row in s["ARC"] + s["LINE"] + s["PAD"]:
            if row["netName"] == "D3":
                for k in ("centerY", "startY", "endY"):
                    if k in row:
                        row[k] += 1
        with self.assertRaisesRegex(ValueError, "pitch"):
            inspect_bundle(s, "D")

    def test_guard(self):
        s = sample(routed=False)
        self.assertEqual(prepare(s), seven())
        with self.assertRaises(ValueError):
            prepare(sample())
        for change in [dict(locked=False), dict(centerX=0), dict(netName="D3")]:
            s = sample(routed=False)
            s["PAD"][-1].update(change)
            with self.assertRaises(ValueError):
                prepare(s)

    def test_hole_and_reference(self):
        s = sample(routed=False)
        s["PAD"][4]["centerY"] += 1
        with self.assertRaisesRegex(ValueError, "clearance"):
            prepare(s)
        s = sample(routed=False)
        s["POURED"] = []
        with self.assertRaisesRegex(ValueError, "return"):
            prepare(s)

    def test_expected_ground_patch_and_unchanged_pads(self):
        before, after = sample(routed=False), sample()
        with self.assertRaisesRegex(ValueError, "fill"):
            audit(before, after, "D")
        after["FILL"] = [dict(layerId=2, netName="GND")]
        after["PAD"].reverse()
        self.assertEqual(audit(before, after, "D")["D"]["arcs"], 28)
        after["PAD"][0]["centerY"] += 1
        with self.assertRaisesRegex(ValueError, "PAD"):
            audit(before, after, "D")

    def test_unexpected_net(self):
        before, after = sample(routed=False), sample()
        after["ARC"].append(dict(netName="EXTRA"))
        with self.assertRaisesRegex(ValueError, "signal"):
            audit(before, after, "D")
