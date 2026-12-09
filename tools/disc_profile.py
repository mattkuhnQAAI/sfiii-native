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

def identify(disc, manifest, profiles=ROOT/'profiles'):
    identity = content_id(manifest)
    records = registered_profiles(profiles)
    for path, profile in records:
        if profile.get('content_sha256') == identity:
            return path, profile
    matches = [(path, profile) for path, profile in records if matches_data_track(manifest, profile)]
    if len(matches) == 1:
        return matches[0]
    raise ValueError('Unsupported disc contents (unregistered revision): '+disc.ip.product+' '+disc.ip.version+
                     ' (content ID '+identity+'). File names and patch labels are not sufficient to choose native load addresses. '
                     'This revision needs its own reviewed profile; existing saves and builds were not replaced.')

def verify_inventory(work, profile):
    manifest = json.loads((Path(work)/'manifest.json').read_text())
    if profile.get('content_sha256'):
        if content_id(manifest) != profile['content_sha256'] and not matches_data_track(manifest, profile):
            raise ValueError('Inventory contents do not match the selected revision profile')
    else:
        hashes = json.loads((Path(work)/'hashes.json').read_text())
        if not any(v['sha256'] == profile['track1_sha256'] for v in hashes.values()):
            raise ValueError('Inventory revision does not match profile')
    return manifest
