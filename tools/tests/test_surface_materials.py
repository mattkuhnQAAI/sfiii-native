from contextlib import redirect_stderr, redirect_stdout
import hashlib
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "offline-assets"))
import surface_materials


class SurfaceMaterialTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.textures = self.root / "assets"
        self.receipts = self.root / "receipts"
        self.receipts.mkdir()

    def image(self, value, location, *, category="world", floor=False, wall=False, opaque=True):
        rgba = bytes([value, 64, 32, 255 if opaque else 0]) * 8
        key = hashlib.sha256(b"8x1:" + rgba).hexdigest()
        store = self.textures / key
        store.mkdir(parents=True, exist_ok=True)
        (store / "original.rgba").write_bytes(rgba)
        return dict(id=key, width=8, height=1, location=location, tileable=floor,
                    architecture=wall, opaque=opaque, category=category), surface_materials.fingerprint(8, 1, rgba)

    def receipt(self, name, scenario, images):
        (self.receipts / f"{name}.json").write_text(json.dumps(dict(
            schema="SF3-OFFLINE-EXTRACT-1", scenario=scenario, source=name, images=images,
        )), encoding="utf8")

    def generate(self, out, *options):
        with redirect_stdout(io.StringIO()):
            surface_materials.main(["--receipts", str(self.receipts), "--assets", str(self.textures),
                                    "--out", str(out), *options])

    def test_map_roles_and_shared_sprite_exclusion(self):
        expected = {}
        for scenario in (1, 2, 3):
            floor, ground_key = self.image(scenario, "chunk-6/Primary/floor", floor=True, opaque=False)
            wall, wall_key = self.image(scenario + 8, "chunk-6/Primary/wall", wall=True)
            shared, _ = self.image(16, "chunk-6/Primary/floor", floor=True)
            furniture, _ = self.image(24, "chunk-6/Primary/prop")
            chest, _ = self.image(32, "chunk-6/Chest/texture", wall=True)
            self.receipt(f"map{scenario}.MPD", scenario, [floor, wall, shared, furniture, chest])
            expected[scenario] = {ground_key, wall_key}
        sprite, _ = self.image(16, "chr/icon", category="sprites")
        self.receipt("character.CHR", 1, [sprite])
        self.assertEqual(surface_materials.collect([self.receipts], [self.textures]), expected)

    def test_release_catalog_combines_animated_floors_from_all_scenarios(self):
        shared, common = self.image(8, "animation-0", floor=True)
        expected = {common}
        for scenario in (1, 2, 3):
            floor, key = self.image(scenario, "animation-1", floor=True)
            self.receipt(f"map{scenario}.MPD", scenario, [floor, shared])
            expected.add(key)
        staged = self.root / "staged.txt"
        self.generate(staged, "--require-all-scenarios")
        self.assertEqual(staged.read_text().splitlines(), [f"{key:016x}" for key in sorted(expected)])

    def test_release_catalog_preserved_when_a_scenario_loses_its_only_material(self):
        for scenario in (1, 2, 3):
            floor, _ = self.image(scenario, "animation-1", floor=True)
            self.receipt(f"map{scenario}.MPD", scenario, [floor])
        sprite, _ = self.image(2, "chr/icon", category="sprites")
        self.receipt("character.CHR", 1, [sprite])
        shipped = self.root / "surface-materials.txt"
        with patch.object(surface_materials, "SHIPPED_CATALOG", shipped):
            for out, options in [(shipped, ()), (self.root / "staged.txt", ("--require-all-scenarios",))]:
                with self.subTest(out=out):
                    out.write_bytes(b"original")
                    with redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit) as error:
                        self.generate(out, *options)
                    self.assertEqual(error.exception.code, 2)
                    self.assertIn("exclusions for Scenario 2", stderr.getvalue())
                    self.assertEqual(out.read_bytes(), b"original")

    def test_single_disc_custom_catalog_allowed(self):
        floor, key = self.image(1, "animation-0", floor=True)
        self.receipt("one.MPD", 1, [floor])
        custom = self.root / "surface-materials.txt"
        with redirect_stderr(io.StringIO()) as stderr, self.assertRaises(SystemExit):
            self.generate(custom, "--require-all-scenarios")
        self.assertIn("Scenario 2, Scenario 3", stderr.getvalue())
        self.assertFalse(custom.exists())
        self.generate(custom)
        self.assertEqual(custom.read_text().splitlines(), [f"{key:016x}"])


if __name__ == "__main__":
    unittest.main()
