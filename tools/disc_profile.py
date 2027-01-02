"""Revision identity independent of BIN splitting, filenames and CHD compression."""
import hashlib
import json
from pathlib import Path
import re
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]

def registered_profiles(profiles=ROOT/'profiles'):
    """Only explicitly shipped revision profiles authorize native preparation."""
    records = []
    seen = set()
    for path in sorted(Path(profiles).glob('*.json')):
        profile = json.loads(path.read_text(encoding='utf-8-sig'))
        identifier = profile.get('id')
        if not isinstance(identifier, str) or not identifier or identifier in seen:
            raise ValueError('Invalid or duplicate revision profile ID')
        if type(profile.get('scenario')) is not int or profile['scenario'] not in (1,2,3,4):
            raise ValueError('Invalid revision scenario')
        seen.add(identifier)
        records.append((path,profile))
    return records

def profile_scenario(identifier, profiles=ROOT/'profiles'):
    return next((p['scenario'] for _,p in registered_profiles(profiles) if p['id']==identifier), None)

def content_id(manifest):
    return hashlib.sha256(json.dumps(manifest,sort_keys=True,separators=(',',':')).encode()).hexdigest()

def data_track_id(manifest):
    """Fingerprint the boot header and all filesystem data independently of CD audio."""
    return content_id({key: manifest[key] for key in ('ip_sha1', 'files')})

def matches_data_track(manifest, profile):
    return bool(profile.get('data_track_sha256')) and data_track_id(manifest) == profile['data_track_sha256']

def program_candidates_id(manifest):
    """Fingerprint BIN files inspected by the module audit, for diagnostics."""
    return content_id({name: record for name, record in manifest['files'].items()
                       if name.upper().endswith('.BIN')})

# Exact 2026 add-on reports from #29. Keep the original content ID for
# build isolation. Scenario 2 uses different BOOT seeds for each layout.
MODDED_DISCS = {
    "7f70e6dc218b46c67e7edebf2942cd2080024c5b662ec936d8bea90cea52512a": (
        "887ce15b89dc06ee5a7f916dd11190e07b59f01fb61307a74158fd7712046cf1",
        "fb1b4e76140a70c648e3012f4a8e105fe6843ffd623f43c92c4696618917b926",
        {117672: "scenario1-translation-v25_1-addons"}),
    "16b0d1c3ba59062af5f02bb50b9bdfe101c826f200e75bb8a13a17e195b50596": (
        "7ea10ef40e7ca21ec1b13386247f4f0b92c673d5c83d1d22c4273d4618e9a653",
        "4212bd0aeeba9392c6b29cff3a2d34c260f820952c7217f3034f20139950e4f7",
        {123940: "scenario2-translation-v25_1-addons-v1_003",
         123872: "scenario2-translation-v25_1-addons-v2_000"}),
    "e7f1e40a9cef12d6433eab2a0527bfb80f83d51512ddd44f04e74b6fa7698013": (
        "6f7c3e12a13e1e850a6583dcd037550b9624ea1dd7fde0b66934fab748d18b45",
        "371ddc4a53c7a8bd7409ed6c32e78b6ee040889665745defe9a4859adaa7ba4d",
        {124272: "scenario3-translation-v25_1-addons-redump"}),
}

def modded_profile_id(manifest, identity):
    record = MODDED_DISCS.get(identity)
    if record is None:
        return None
    data, programs, layouts = record
    if data_track_id(manifest) != data or program_candidates_id(manifest) != programs:
        return None
    return layouts.get(manifest['files'].get('/1ST.BIN', {}).get('size'))

# Only artwork and root X5 dialogue banks can vary within a translation
# family. Keep the complete file list, IP, 1ST.BIN, overlays, containers
# and all other files pinned. Never use this as the build or save identity.
def translation_layout_id(manifest):
    files = manifest.get('files')
    if not isinstance(files, dict) or '/1ST.BIN' not in files or not manifest.get('ip_sha1'):
        return None
    pinned = {}
    for name, record in files.items():
        if (re.fullmatch(r'/X5[A-Z0-9_]+\.BIN', name) or
                name.endswith(('.SPR', '.MPD', '.CHR', '.CHP', '.TXT'))):
            if (not isinstance(record, dict) or type(record.get('size')) is not int or record['size'] <= 0 or
                    not isinstance(record.get('sha1'), str) or
                    not re.fullmatch('[0-9a-f]{40}', record['sha1'])):
                return None
            pinned[name] = None
        else:
            pinned[name] = record
    return content_id(dict(ip_sha1=manifest['ip_sha1'], files=pinned))


TRANSLATION_LAYOUTS = {
    'c84c66c676db3d2d9b4256987e68bff1c9000d7bd548b347f20c1746b21d14c6': 'premium-en',
    '1217349982112aa68099f0c4c357ec339151f64e5e710b8b2dbf1f17acc595f3': 'premium-jp',
    '3b81cb0f6e499ad984da05fb05d93327db1415ec50f3be126d7260dfc0ca627e': 'scenario1-translation-v25_1',
    # Issue 32, V24 header. Experimental mapping, including seven distinct overlay hashes.
    'c9699a5612872705c928899432b9cbf9a9ba4aa6dd4230f15bd46786f8b5ed56': 'scenario1-translation-v25_1',
    '59b1c957d287440fbdcc68818239fd9062f2340d71e42141e7584a720ddf6e8f': 'scenario1-translation-v25_1-addons',
    '322bc4c28373693163c71675bcc27315565048c8eb45d680aab677971426ff4d': 'scenario1-usa-v1_001',
    'e5cfe44c1671ee2d705d1a546ba837bf56206ec21967e3499d9f92677aa68d61': 'scenario2-supplied-v1003',
    'a51c7e8ab67c6dc3dd9ae62ba4d9d20e2c66845d69ff9ea7d2d9c11b000b39d3': 'scenario2-translation-v24',
    '58e71556d54e91c0ac4faa5def4358bf8dd737c596fbb5bd3a82a0e85ceed925': 'scenario2-translation-v25_1-addons-v1_003',
    '67ab559b873ce7514871185f2b2f77d2cc7b435eeba6d41a730a250f9b0320f0': 'scenario2-translation-v25_1-upgrade',
    '64880543d359bcf12a2b3e1de22a91043e34fe60afae8cf0cfde29c707aad4fb': 'scenario3-japan-v1_001',
    '02d524ade65ec9c2cccd0d1f6bb5571c729483e144ce4e97a2b39d6f61da6027': 'scenario3-translation-v25_1-addons-redump',
    '88cfcbdd2b3681149783fcd880b73705213a083dd7799bccbf1994873f86ff42': 'scenario3-v25_1-clean-049666dd',
}

def compatibility_profile(manifest, profiles=ROOT/'profiles'):
    """Choose a reviewed mapping for an isolated test of a changed data disc."""
    programs = program_candidates_id(manifest)
    matches = []
    for path, profile in registered_profiles(profiles):
        if (profile.get('boot_header_sha1') != manifest['ip_sha1'] or
                profile.get('program_candidates_sha256') != programs):
            continue
        sources = [m.get('source_file', m['file']) for m in profile.get('modules', [])]
        sources.extend(c['file'] for c in profile.get('module_containers', []))
        if all(name.upper().endswith('.BIN') for name in sources):
            matches.append((path, profile))
    if len(matches) != 1:
        raise ValueError('An isolated boot test needs one reviewed profile with matching boot and program files.')
    path, profile = matches[0]
    return path, dict(profile, content_sha256=content_id(manifest))

def redump_data_track(disc, dat_path):
    """Match the first raw data track against a local Redump XML DAT."""
    track = disc.data
    if track.mode != 'MODE1/2352':
        return dict(status='raw MODE1/2352 data track required')
    size = track.frames * track.sector_size
    digest = hashlib.sha1()
    with Path(track.path).open('rb') as stream:
        stream.seek(track.file_offset)
        remaining = size
        while remaining:
            block = stream.read(min(1024 * 1024, remaining))
            if not block:
                raise ValueError('Disc data track ended before the declared length')
            digest.update(block)
            remaining -= len(block)
    checksum = digest.hexdigest()
    matches = set()
    with Path(dat_path).open('rb') as source:
        for _, entry in ET.iterparse(source, events=('end',)):
            if entry.tag not in ('game', 'machine'):
                continue
            title = entry.get('name', '')
            if title.casefold().startswith('shining force iii'):
                for rom in entry.findall('rom'):
                    named_track = re.search(r'\(Track (\d+)\)', rom.get('name', ''), re.I)
                    if named_track and int(named_track[1]) != 1:
                        continue
                    if rom.get('size') == str(size) and rom.get('sha1', '').lower() == checksum:
                        matches.add(title)
            entry.clear()
    return dict(status='data track matched' if matches else 'no data track match',
                data_track_sha1=checksum, data_track_bytes=size, editions=sorted(matches))

def unregistered_report(disc, manifest, profiles=ROOT/'profiles', *, redump_dat=None):
    programs = program_candidates_id(manifest)
    comparisons = []
    for _, profile in registered_profiles(profiles):
        boot_matches = manifest['ip_sha1'] == profile.get('boot_header_sha1')
        programs_match = programs == profile.get('program_candidates_sha256')
        header_labels_match = (manifest['product'], manifest['version']) == (
            profile.get('product'), profile.get('version'))
        if boot_matches or programs_match or header_labels_match:
            comparisons.append(dict(profile_id=profile['id'], scenario=profile['scenario'],
                                    boot_header_matches=boot_matches if 'boot_header_sha1' in profile else None,
                                    program_candidates_match=programs_match if 'program_candidates_sha256' in profile else None,
                                    header_labels_match=header_labels_match))
    report = dict(content_sha256=content_id(manifest), data_track_sha256=data_track_id(manifest),
                  program_candidates_sha256=programs, disc_header=disc.ip.describe(),
                  manifest=manifest, profile_comparisons=comparisons,
                  status='unregistered; native compatibility not established')
    if redump_dat is not None:
        try:
            report['redump'] = redump_data_track(disc, redump_dat)
        except (OSError, ValueError, ET.ParseError) as error:
            report['redump'] = dict(status='DAT comparison unavailable', error=type(error).__name__)
    return report

def boot_bytes(disc):
    raw = getattr(disc.ip, 'raw', b'')
    return raw[:getattr(disc.ip, 'ip_size', 0) or len(raw)]

def product_variants(manifest, boot, products):
    """Reconstruct known labels in memory. Never change the actual build ID."""
    if len(boot) < 48 or hashlib.sha1(boot).hexdigest() != manifest.get('ip_sha1'):
        return
    for product in sorted(set(products)):
        label = product.encode('latin-1')
        if not 0 < len(label) <= 10:
            continue
        canonical = boot[:32] + label.ljust(10, b' ') + boot[42:]
        yield dict(manifest, product=product, ip_sha1=hashlib.sha1(canonical).hexdigest())

def matching_records(manifest, records):
    identity = content_id(manifest)
    mapping = modded_profile_id(manifest, identity)
    exact = [(path, p) for path, p in records if p.get('content_sha256') == identity or (mapping and p.get('id') == mapping)]
    matched = exact or [(path, p) for path, p in records if matches_data_track(manifest, p)]
    if matched:
        return matched
    # Both launchers, probe and post-extraction verification use this rule.
    # Retain the base content ID so the launcher isolates this build by its
    # actual disc digest and refuses to reuse another edition's save folder.
    layout = TRANSLATION_LAYOUTS.get(translation_layout_id(manifest))
    if not layout:
        return []
    return [(path, dict(profile, translation_variant=True))
            for path, profile in records if profile.get('id') == layout]

def identify(disc, manifest, profiles=ROOT/'profiles'):
    identity = content_id(manifest)
    records = registered_profiles(profiles)
    matches = matching_records(manifest, records)
    if not matches:
        products = (p.get('product', '') for _, p in records)
        matches = list({path: (path, p)
                        for variant in product_variants(manifest, boot_bytes(disc), products)
                        for path, p in matching_records(variant, records)}.values())
    if len(matches) == 1:
        return matches[0]
    raise ValueError('Unsupported disc contents (unregistered revision): '+disc.ip.product+' '+disc.ip.version+
                     ' (content ID '+identity+'). File names and patch labels are not sufficient to choose native load addresses. '
                     'This revision needs its own reviewed profile; existing saves and builds were not replaced.')

def verify_inventory(work, profile):
    manifest = json.loads((Path(work)/'manifest.json').read_text())
    if profile.get('content_sha256'):
        records = [(None, profile)]
        if not matching_records(manifest, records):
            header = Path(work)/'inventory-boot.bin'
            boot = header.read_bytes() if header.is_file() and header.stat().st_size <= 32768 else b''
            variants = product_variants(manifest, boot, [profile.get('product', '')])
            if any(matching_records(v, records) for v in variants):
                return manifest
            raise ValueError('Inventory contents do not match the selected revision profile')
    else:
        hashes = json.loads((Path(work)/'hashes.json').read_text())
        if not any(v['sha256'] == profile['track1_sha256'] for v in hashes.values()):
            raise ValueError('Inventory revision does not match profile')
    return manifest
