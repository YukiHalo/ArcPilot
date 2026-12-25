"""Synthetic one-page review fixtures with deliberate errors."""
import unittest

from arcpilot.crosscheck import compare, stamp, verify


class CrossCheckTests(unittest.TestCase):
    def setUp(self):
        self.sch = {"projectId": "p", "components": {"c": {
            "props": {"Designator": "J1", "Unique ID": "c", "Footprint": "f"},
            "pinInfoMap": {str(i): dict(number=str(i), net=net)
                           for i, net in enumerate(("Vin", "GND", ""), 1)}}}}
        self.j = dict(designator="J1", uniqueId="c", footprint="f", pads=[
            dict(padNumber=str(i), net=net) for i, net in enumerate(("VIN", "GND", ""), 1)])
        self.pcb = dict(projectId="p", components=[self.j])

    def review(self):
        return compare(self.sch, self.pcb, project="p", canaries={("J1", "2"): "GND"})

    def test_every_pin_including_blank_and_case_normalization(self):
        self.assertEqual(self.review(), dict(components=1, pins=3, blank=1, nets=2,
                                             singletons=["GND", "VIN"]))

    def test_editor_component_readback(self):
        self.j["footprint"] = {"uuid": "f", "name": "same label"}
        self.assertEqual(self.review()["pins"], 3)
        self.j["footprint"]["uuid"] = "g"
        with self.assertRaisesRegex(ValueError, "footprint"):
            self.review()

    def test_wrong_case_merge(self):
        self.j["pads"][2]["net"] = "Vin"
        with self.assertRaisesRegex(ValueError, "collision"):
            self.review()

    def test_wrong_pin_even_if_both_designs_agree(self):
        self.sch["components"]["c"]["pinInfoMap"]["2"]["net"] = "VIN2"
        self.j["pads"][1]["net"] = "VIN2"
        with self.assertRaisesRegex(ValueError, "unexpected"):
            self.review()

    def test_missing_swapped_and_extra_pad(self):
        for pads in [[("1", "GND"), ("2", "VIN"), ("3", "")],
                     [("1", "VIN"), ("2", "GND")],
                     [("1", "VIN"), ("2", "GND"), ("3", ""), ("4", "")]]:
            self.j["pads"] = [dict(padNumber=n, net=v) for n, v in pads]
            with self.assertRaisesRegex(ValueError, "pin mismatch"):
                self.review()

    def test_no_silent_zero_or_duplicate_match(self):
        self.j["pads"].append(self.j["pads"][0])
        with self.assertRaises(ValueError):
            self.review()
        self.j["pads"].clear()
        with self.assertRaises(ValueError):
            self.review()
        self.pcb["components"].clear()
        with self.assertRaises(ValueError):
            self.review()

    def test_identity(self):
        for row, field in ((self.pcb, "projectId"), (self.sch, "projectId"),
                           (self.j, "uniqueId"), (self.j, "footprint")):
            old = row[field]
            row[field] = "other"
            with self.assertRaises(ValueError):
                self.review()
            row[field] = old

    def test_evidence_scope_and_content(self):
        capture = ("p", "main", "sch", b"saved page")
        files = dict(image=b"pic", drc=b"[]")
        saved = stamp(*capture, **files)
        self.assertEqual(verify(saved, *capture, **files), saved)
        for i, alt in enumerate(("other", "another", "pcb", b"edited")):
            fresh = list(capture)
            fresh[i] = alt
            with self.assertRaises(ValueError):
                verify(saved, *fresh, **files)
        for changed in ({}, dict(image=b"pic"), dict(files, image=b"old"),
                        dict(files, drc=b"bad"), dict(files, drc=b"")):
            with self.assertRaises(ValueError):
                verify(saved, *capture, **changed)

    def test_exports_reject_lost_part_binding_or_channel(self):
        from copy import deepcopy
        from arcpilot.crosscheck import exports
        self.sch.update(version="2.0.0")
        props = self.sch["components"]["c"]["props"]
        props.update(Device="device", Symbol="sym", **{"Channel ID": "A"})
        args = dict(project="p", canaries={("J1", "1"): "VIN"})
        self.assertEqual(exports(self.sch, self.sch, **args)["pins"], 3)
        for field in ("Device", "Unique ID", "Channel ID", "Symbol"):
            bad = deepcopy(self.sch)
            del bad["components"]["c"]["props"][field]
            with self.assertRaises((KeyError, ValueError)):
                exports(self.sch, bad, **args)
