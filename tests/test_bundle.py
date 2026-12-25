import math
import unittest

from arcpilot.arc_lab import fixture, seven
from arcpilot.bend import corridor
from arcpilot.bundle import mil, micron, parallel


class BundleTests(unittest.TestCase):
    def test_boundary(self):
        for value in [-100000, -25.4, 0, 0.1, 12345.67, 400000]:
            self.assertLessEqual(abs(micron(mil(value))-value), .00128)

    def test_corridor(self):
        self.assertEqual(corridor(5, .254, .381, 2.794)["spare_um"], 0)
        with self.assertRaisesRegex(ValueError, "0.294 mm"):
            fixture("A", "2.500")

    def test_side_margins(self):
        with self.assertRaisesRegex(ValueError, "0.054 mm"):
            seven(254)
        self.assertEqual(len(seven()), 7)

    def test_symmetry_and_nominal_pitch(self):
        for g in "ABC":
            for i, path in enumerate(fixture(g).values()):
                self.assertEqual(path[0][1], path[-1][3])
                self.assertEqual(path[0][0]+path[-1][2], 2400)
                self.assertEqual(sum(p[4] for p in path), 0)
                for a, b in zip(path, path[1:]):
                    self.assertEqual(a[2:4], b[:2])
                if i:
                    for prev, curr in zip(previous, path):
                        self.assertAlmostEqual(math.dist(prev[:2], curr[:2]), 25, delta=.00015)
                previous = path

    def test_mirrored_bend(self):
        for a in [30, 45, 60, 90, 120, 180]:
            left = parallel(0j, 0, [(2000, a)], 4, .2, .2, 2)
            right = parallel(0j, 0, [(2000, -a)], 4, .2, .2, 2)
            for x, y in zip(left, reversed(right)):
                self.assertAlmostEqual(x[0].end, y[0].end.conjugate())

    def test_constant_centre(self):
        for i, path in enumerate(parallel(0j, 0, [(2000, 90)], 5, .2, .2, 2)):
            self.assertAlmostEqual(path[0].end, (2800-i*400)+2000j)

    def test_bad_steps(self):
        for pair in [(0, 90), (-80, 0), (70, 90), (950, 181), (math.inf, 0), (2000, math.nan)]:
            with self.assertRaises(ValueError):
                parallel(1j, 0, [pair], 5, .2, .2, 2)
        with self.assertRaises(ValueError):
            parallel(0j, 0, [], 5, .2, .2, 2)

    def test_inner_radius_at_limit(self):
        with self.assertRaisesRegex(ValueError, "radius"):
            parallel(0j, 0, [(900, -90)], 5, .2, .2, 2)
