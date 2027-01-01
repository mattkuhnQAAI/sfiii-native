"""Offline review of decoded map textures and VDP1 captures. Never edits game data."""
import argparse
import collections
import hashlib
import json
from pathlib import Path
import struct


def edges(pixels, w, h):
    """Test both axes and both polarities. Keep low confidence hits for review."""
    hits = []
    for axis, width, height, step, stride in [('x', w, h, 1, w), ('y', h, w, w, 1)]:
        if min(width, height) < 16 or height % 2:
            continue
        for x in (0, 1, width-2, width-1):
            col = pixels[x*step:x*step+stride*height:stride]
            diffs = [b-a for a, b in zip(col[::2], col[1::2])]
            n = len(diffs)
            strength = sum(map(abs, diffs)) / n
            same = max(sum(d > 8 for d in diffs), sum(d < -8 for d in diffs))
            if same >= n*.9 and strength > 18:
                hits.append([axis, x, 'bright' if sum(diffs)>0 else 'dark', round(strength, 1)])
    # The 24px animated strip moves between two columns.
    if w == h == 24:
        columns = (22,23,22,22,22,22,23,23,22,22,22,22)
        offsets = [pixels[(2*y+1)*w+x]-pixels[(2*y)*w+x] for y,x in enumerate(columns)]
        if sum(d>8 for d in offsets)>=11 or sum(d< -8 for d in offsets)>=11:
            hits.append(['staggered',22,'bright' if sum(offsets)>0 else 'dark',
                         round(sum(map(abs,offsets))/12,1)])
    return hits


def captures(path):
    data = path.read_bytes()
    if len(data) != 1315360:
        raise ValueError('unexpected capture size')
    pc = ret = 0
    draws = collections.Counter()
    for _ in range(65536):
        ctrl, link, mode, _, src, size = struct.unpack_from('>6H', data, pc)
        if ctrl & 0x8000:
            break
        jump = (ctrl >> 12) & 7
        if jump < 4 and ctrl & 15 == 2 and mode & 56 == 40:
            draws[src*8, mode, (size>>8 & 63)*8, size & 255] += 1
        if jump % 4 == 2:
            ret = pc + 32
        pc = (pc+32, link*8, link*8, ret)[jump % 4] & 0x7ffff
    else:
        raise ValueError('unterminated command list')
    for (start, mode, w, h), count in draws.items():
        if min(w,h)<16 or start+w*h*2 > 0x80000:
            continue
        raw = data[start:start+w*h*2]
        yield raw, w, h, dict(file=str(path), address=hex(start), mode=hex(mode), draws=count)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--store', type=Path, required=True)
    parser.add_argument('--receipts', type=Path, nargs='+', required=True)
    parser.add_argument('--captures', type=Path, help='Text file listing local dump paths')
    parser.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    hits, errors, seen = [], [], {}
    maps = collections.Counter()
    dumps = 0
    for folder in args.receipts:
        for path in folder.glob('*.json'):
            try:
                with path.open('rb') as stream:
                    if b'.mpd' not in stream.read(1024).lower():
                        continue
                r = json.loads(path.read_bytes())
                if Path(r['source']).suffix.lower() != '.mpd':
                    continue
                if r['status'] != 'extracted':
                    errors.append([str(path),r['status']])
                for i in r['images']:
                    w, h = i['width'], i['height']
                    if i['category'] != 'world' or not i['opaque'] or min(w,h)<16:
                        continue
                    key = i['id']
                    if key not in seen:
                        if len(key)!=64 or any(c not in '0123456789abcdef' for c in key):
                            raise ValueError('invalid texture ID')
                        file = Path(key)/'original.rgba'
                        local = folder.parent/'assets'/file
                        raw = (local if local.is_file() else args.store/file).read_bytes()
                        if len(raw)!=4*w*h or hashlib.sha256(f'{w}x{h}:'.encode()+raw).hexdigest()!=key:
                            raise ValueError('texture mismatch')
                        seen[key] = edges([(a+b+c)//3 for a,b,c,_ in struct.iter_unpack('BBBB',raw)],w,h)
                    if seen[key]:
                        hits.append(dict(scenario=r['scenario'],file=Path(r['source']).name,
                                         location=i['location'],id=key,edges=seen[key]))
                if r['status']=='extracted':
                    maps[r['scenario']] += 1
            except (KeyError, ValueError, OSError) as error:
                errors.append([str(path),str(error)])
    if args.captures:
        for name in set(args.captures.read_text(encoding='utf-8-sig').splitlines()):
            try:
                for raw,w,h,info in captures(Path(name)):
                    values = struct.unpack(f'>{w*h}H',raw)
                    if min(values)<32768:
                        continue
                    found = edges([((v&31)+(v>>5&31)+(v>>10&31))*8//3 for v in values],w,h)
                    if found:
                        hits.append(dict(info,size=[w,h],edges=found))
                dumps += 1
            except (ValueError,OSError) as error:
                errors.append([name,str(error)])
    report = dict(maps=maps,unique_map_textures=len(seen),captures=dumps,errors=errors,
                  review_candidates=hits)
    args.out.write_text(json.dumps(report,indent=2),encoding='utf8')
    print(maps,len(seen),dumps,len(hits),'errors',len(errors))
    if not maps:
        raise SystemExit("No complete maps found")
    if errors:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
