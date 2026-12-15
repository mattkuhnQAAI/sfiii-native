"""Build a floor and wall material list from locally decoded SFIII textures."""
import argparse
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import re
import struct


SHIPPED_CATALOG = Path(__file__).resolve().parents[2] / "profiles" / "surface-materials.txt"


def fingerprint(width, height, rgba):
    mask = (1 << 64) - 1

    def mix(state, value):
        return state ^ ((value + 0x9E3779B97F4A7C15 + (state << 6) + (state >> 2)) & mask)

    result = mix(0, width << 32 | height)
    for red, green, blue, alpha in struct.iter_unpack("4B", rgba):
        result = mix(result, alpha << 24 | red << 16 | green << 8 | blue)
    return result


def collect(receipt_dirs, stores):
    candidates = defaultdict(dict)
    excluded = set()
    for directory in receipt_dirs:
        for file in sorted(directory.glob("*.json")):
            receipt = json.loads(file.read_bytes())
            if receipt.get("schema") != "SF3-OFFLINE-EXTRACT-1":
                continue
            source = Path(receipt["source"]).suffix.lower()
            for image in receipt["images"]:
                key = image["id"]
                if re.fullmatch("[0-9a-f]{64}", key) is None:
                    continue
                category = image["category"]
                primary = "/Primary/" in image["location"]
                animated = image["location"].startswith("animation-")
                if category != "world" or not (primary or animated):
                    excluded.add(key)
                elif source == ".mpd" and (
                    image["tileable"] or (primary and image["opaque"] and image.get("architecture"))
                ):
                    candidates[receipt["scenario"]][key] = image

    sets = {}
    fingerprints = {}
    for scenario, assets in sorted(candidates.items()):
        result = set()
        for key in assets.keys() - excluded:
            if key not in fingerprints:
                image = assets[key]
                width, height = image["width"], image["height"]
                if not (0 < width <= 504 and width % 8 == 0 and 0 < height <= 255):
                    continue
                paths = [store / key / "original.rgba" for store in stores]
                path = next((path for path in paths if path.is_file()), None)
                if path is None:
                    raise FileNotFoundError(f"Missing source texture {key}")
                rgba = path.read_bytes()
                header = f"{width}x{height}:".encode("ascii")
                if len(rgba) != width * height * 4 or hashlib.sha256(header + rgba).hexdigest() != key:
                    raise ValueError(f"Invalid source texture {path}")
                fingerprints[key] = fingerprint(width, height, rgba)
            result.add(fingerprints[key])
        sets[scenario] = result
    return sets


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--receipts", type=Path, action="append", required=True)
    parser.add_argument("--assets", type=Path, action="append", required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--require-all-scenarios", action="store_true",
                        help="Require verified materials from Scenarios 1, 2 and 3 when staging a release catalog")
    args = parser.parse_args(argv)
    materials = collect(args.receipts, args.assets)
    if args.require_all_scenarios or args.out.resolve() == SHIPPED_CATALOG.resolve():
        missing = [f"Scenario {scenario}" for scenario in (1, 2, 3) if not materials.get(scenario)]
        if missing:
            parser.error("no verified map surfaces remain after exclusions for " + ", ".join(missing))
    if not any(materials.values()):
        parser.error("no verified map surfaces in the supplied receipts")
    for scenario, keys in materials.items():
        print(f"Scenario {scenario}: {len(keys)} floor and wall materials")
    combined = set().union(*materials.values())
    staging = args.out.with_suffix(".tmp")
    staging.write_text("".join(f"{value:016x}\n" for value in sorted(combined)), encoding="ascii")
    staging.replace(args.out)


if __name__ == "__main__":
    main()
