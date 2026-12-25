"""Tiny synthetic snapshots, including failures reproduced on the editor."""
import json
import unittest

from arcpilot.sample_check import check, expected, SPECS
from arcpilot.sampling import design


def fixture():
    bodies, wires, components, source = [], [], {}, []

    def atom(kind, **d):
        source.append(json.dumps(dict(type=kind)) + "||" + json.dumps(d) + "|")

    for ref, (x, y, nets) in expected("AB").items():
        sku, value = SPECS[ref[0]]
        props = dict(Designator=ref, Value=value, Device="d", Footprint="f", Symbol="s")
        props["Supplier Part"] = sku
        components[ref] = dict(props=props, pinInfoMap={"1": dict(net=nets[0]), "2": dict(net=nets[1])})
        connector = ref.startswith("J")
        dy = 28 if connector else 19
        atom("ATTR", key="Designator", value=ref, valueVisible=True, x=x, y=-y-dy)
        pins = []
        bodies.append(dict(type="part", ref=ref, rotation=0, x=x, y=y, pins=pins,
                           label=["Value", True, x, y-dy]))
        for i, net in enumerate(nets):
            side = (1 if x == 205 else -1) if connector else (1 if i else -1)
            px, py = x + side*(25 if connector else 20), y + (5-10*i if connector else 0)
            pins.append([str(i+1), px, py])
            end = px + 20*side
            flag = connector and i
            bodies.append(dict(type="netflag" if flag else "netport", x=end, y=py,
                               rotation=0 if side > 0 else 180, pins=[["1", end, py]],
                               label=[net, True, end+56*side, py]))
            wires.append([[px, py, end, py], ""])
    for group in "AB":
        spec = design(group)
        for x, y, text, *_ in spec["notes"]:
            atom("TEXT", x=x, y=-y, value=text)
        x, y, w, h = spec["frame"]
        atom("RECT", dotX1=x, dotX2=x+w, dotY1=-y, dotY2=h-y)
    return dict(objects=dict(objects=bodies, wires=wires), source="\n".join(source),
                net=dict(components=components), drc=dict(strict=True, errors=[]))


class Review(unittest.TestCase):
    def setUp(self):
        self.data = fixture()
        self.scene = self.data["objects"]

    def test_reopen_permutation(self):
        self.scene["objects"].reverse()
        for line, _ in self.scene["wires"]:
            line[:] = line[2:] + line[:2]
        self.assertFalse(any(check(self.data).values()))

    def test_two_silent_failures(self):
        self.scene["wires"].append([[880, 245, 800, 245], "IN_B"])
        c = next(c for c in self.scene["objects"] if c["x"] == 495 and c["y"] == 370)
        c["label"][2:] = [455, 313]
        report = check(self.data)
        self.assertFalse(report["electrical"] or report["drc"])
        self.assertIn("IN_B 端点未接 (880, 245)", report["geometry"][0])
        self.assertTrue(any("OUT_B 疑似压字 (455, 313)" in s for s in report["visual"]))

    def test_gap_even_if_net_name_unchanged(self):
        self.scene["wires"][10][0][0] -= 5
        self.assertIn("R2.1 接线数 0 (435, 370)", check(self.data)["geometry"])

    def test_wrong_channel_and_missing_binding(self):
        c = self.data["net"]["components"]["C2"]
        c["pinInfoMap"]["1"]["net"] = "OUT_A"
        del c["props"]["Footprint"]
        self.assertEqual(len(check(self.data)["electrical"]), 2)

    def test_missing_note(self):
        self.data["source"] = self.data["source"].replace('"type": "TEXT"', '"type": "HIDDEN"', 1)
        self.assertIn("采样输入", check(self.data)["visual"][0])

    def test_missing_or_duplicate_pin(self):
        self.scene["objects"][0]["pins"][0][0] = "2"
        self.assertTrue(check(self.data)["geometry"])

    def test_unexpected_netlist_ref(self):
        del self.data["net"]["components"]["R1"]
        self.assertIn("R1", check(self.data)["electrical"][0])

    def test_same_number_different_part(self):
        self.data["net"]["components"]["R2"]["props"]["Supplier Part"] = "other"
        self.assertTrue(check(self.data)["electrical"])

    def test_port_too_close(self):
        self.scene["objects"][1]["label"][2] -= 6
        self.assertIn("IN_A", check(self.data)["visual"][0])

    def test_native_warning_preserved(self):
        self.data["drc"]["errors"] = [dict(rule="CHECKFLOATPIN")]
        self.assertTrue(check(self.data)["drc"])
