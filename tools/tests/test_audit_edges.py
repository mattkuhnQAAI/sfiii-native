"""Synthetic edge detection fixtures. No game files required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'offline-assets'))
from audit_edges import edges


class EdgeTests(unittest.TestCase):
    def test_bright_and_dark_stripes(self):
        for w, x in [(32, 31), (48, 46)]:
            for value in (20, 240):
                pixels = [120] * (w*w)
                for y in range(1, w, 2):
                    pixels[y*w+x] = value
                self.assertEqual(edges(pixels, w, w)[0][:2], ['x', x])

    def test_staggered_mud(self):
        pixels = [100]*576
        for y, x in enumerate([22,23,22,22,22,22,23,23,22,22,22,22]):
            pixels[(y*2+1)*24+x] = 200
        self.assertEqual(edges(pixels,24,24)[0][0], 'staggered')

    def test_no_stripe(self):
        self.assertFalse(edges([80]*1024,32,32))
        self.assertFalse(edges([y for y in range(32) for _ in range(32)],32,32))


if __name__ == '__main__':
    unittest.main()
