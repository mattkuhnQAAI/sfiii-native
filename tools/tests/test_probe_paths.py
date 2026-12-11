"""Path-safety checks for probe extract; no disc images required."""
import importlib.util
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
SPEC = importlib.util.spec_from_file_location('probe', ROOT / 'probe.py')
probe = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(probe)


class ProbePathTests(unittest.TestCase):
    def test_safe_disc_path_accepts_nested_names(self):
        self.assertEqual(probe.safe_disc_path('/DIR/FILE.BIN'), Path('DIR') / 'FILE.BIN')
        self.assertEqual(probe.safe_disc_path('1ST.BIN'), Path('1ST.BIN'))

    def test_disc_path_traversal_rejected(self):
        for value in ('/../outside', '/dir/../../outside', '/C:/outside', '/dir\\outside', '', '/'):
            with self.subTest(value=value), self.assertRaises(ValueError):
                probe.safe_disc_path(value)


if __name__ == '__main__':
    unittest.main()
