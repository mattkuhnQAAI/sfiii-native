import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "offline-assets"))
from surface_materials import collect, fingerprint


class SurfaceMaterialTests(unittest.TestCase):
    def test_map_roles_and_shared_sprite_exclusion(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            textures = root / "assets"
            receipts = root / "receipts"
            receipts.mkdir()

            def image(value, location, *, category="world", floor=False, wall=False, opaque=True):
                rgba = bytes([value, 64, 32, 255 if opaque else 0]) * 8
                key = hashlib.sha256(b"8x1:" + rgba).hexdigest()
                store = textures / key
                store.mkdir(parents=True, exist_ok=True)
                (store / "original.rgba").write_bytes(rgba)
                return dict(id=key, width=8, height=1, location=location, tileable=floor,
                            architecture=wall, opaque=opaque, category=category), fingerprint(8, 1, rgba)

            def receipt(name, scenario, images):
                (receipts / f"{name}.json").write_text(json.dumps(dict(
                    schema="SF3-OFFLINE-EXTRACT-1", scenario=scenario, source=name, images=images,
                )), encoding="utf8")

            expected = {}
            for scenario in (1, 2, 3):
                floor, ground_key = image(scenario, "chunk-6/Primary/floor", floor=True, opaque=False)
                wall, wall_key = image(scenario + 8, "chunk-6/Primary/wall", wall=True)
                shared, _ = image(16, "chunk-6/Primary/floor", floor=True)
                furniture, _ = image(24, "chunk-6/Primary/prop")
                chest, _ = image(32, "chunk-6/Chest/texture", wall=True)
                receipt(f"map{scenario}.MPD", scenario, [floor, wall, shared, furniture, chest])
                expected[scenario] = {ground_key, wall_key}
            sprite, _ = image(16, "chr/icon", category="sprites")
            receipt("character.CHR", 1, [sprite])
            self.assertEqual(collect([receipts], [textures]), expected)


if __name__ == "__main__":
    unittest.main()
