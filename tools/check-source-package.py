"""Check the exact Git source selection before publishing; never scan ignored game data."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'tools'))
from package_sources import snapshot


def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--tracked', action='store_true', help='Check the index/committed source, excluding untracked files')
    p.add_argument('--out', type=Path, help='Optional external report path')
    a = p.parse_args()
    _, report = snapshot(ROOT, 'index' if a.tracked else 'development')
    if a.out:
        out = a.out.resolve()
        if out == ROOT or ROOT in out.parents:
            raise ValueError('Write publication reports outside the repository')
        out.write_text(json.dumps(report,indent=2)+'\n')
    print(json.dumps(report,indent=2))
    return 0 if report['passed'] else 1

if __name__ == '__main__':
    raise SystemExit(main())
