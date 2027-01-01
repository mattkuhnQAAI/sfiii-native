"""Select and validate the exact source files used in portable packages."""
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile


def git(root, *args):
    return subprocess.check_output(['git', '-C', root, *args])


def runtime_files(root):
    files = {'LICENSE', 'THIRD_PARTY.md'}
    for name in ('runtime', 'src'):
        directory = root/name
        if not directory.is_dir() or directory.resolve() != directory:
            raise ValueError(f'Missing or redirected runtime directory: {name}')
        for base, dirs, names in os.walk(directory, onerror=raise_walk_error):
            dirs[:] = [d for d in dirs if d not in ('.git', '__pycache__')]
            for d in dirs:
                if (Path(base)/d).resolve() != Path(base)/d:
                    raise ValueError('Redirected runtime directory')
            files.update((Path(base)/n).relative_to(root).as_posix() for n in names
                         if not n.endswith('.pyc') and n != '.git')
    return files


def raise_walk_error(error):
    raise error


def compare_runtime(actual, expected):
    names = runtime_files(expected)
    differences = names ^ runtime_files(actual)
    if differences:
        raise ValueError('Unexpected or missing runtime path: '+min(differences))
    hashes = {}
    for name in sorted(names):
        path = actual/name
        reference = expected/name
        if not path.is_file() or path.resolve() != path or reference.is_symlink():
            raise ValueError('Missing or redirected runtime file: '+name)
        if os.name != 'nt' and (path.stat().st_mode ^ reference.stat().st_mode) & 0o111:
            raise ValueError('Runtime mode differs: '+name)
        data = reference.read_bytes()
        local = path.read_bytes()
        # Only checkout line endings may differ. Always ship the reconstructed bytes.
        if local != data and (b'\0' in data or local.replace(b'\r\n', b'\n') != data):
            raise ValueError('Runtime content differs: '+name)
        hashes[name] = hashlib.sha256(data).hexdigest()
    return hashes


def package_runtime(runtime, commit, patch, destination):
    if git(runtime, 'rev-parse', 'HEAD').decode().strip() != commit:
        raise ValueError('Unexpected upstream runtime revision')
    git(runtime, 'apply', '--reverse', '--check', patch)
    with tempfile.TemporaryDirectory(dir=destination.parent) as tmp:
        clean = Path(tmp)/'source'
        # Never stage changes or write Git objects in the developer's dependency.
        git(runtime, 'clone', '-q', '--no-hardlinks', '--no-checkout', str(runtime), clean)
        git(clean, '-c', 'core.autocrlf=false', 'checkout', '-q', '--detach', commit)
        git(clean, '-c', 'core.autocrlf=false', 'apply', '--index', patch)
        # git apply accepts stale index headers even when the patch applies cleanly.
        actual = git(clean, '-c', 'core.autocrlf=false', 'diff', '--cached', '--no-renames', '--abbrev=7')
        headers = rb'^(?:diff --git |index ).+$'
        if re.findall(headers, actual, re.M) != re.findall(headers, patch.read_bytes(), re.M):
            raise ValueError('Runtime patch file list or object IDs differ from reconstruction')
        hashes = compare_runtime(runtime, clean)
        destination.mkdir()
        for name in hashes:
            target = destination/name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(clean/name, target)
        return hashes


FORBIDDEN = {'.bin', '.cue', '.iso', '.chd', '.wav', '.sav', '.state', '.exe', '.dll',
             '.obj', '.o', '.lib', '.pdb', '.png', '.jpg', '.zip', '.7z', '.log'}
ALLOWED_TOP = {'native', 'profiles', 'tools', 'docs', 'LICENSES', 'desktop'}
ALLOWED_ROOT = {'.recomp.json', '.recomp-2.json', '.recomp-3.json', '.recomp-4.json', '.gitignore', '.gitattributes', '.github/FUNDING.yml', '.github/workflows/portable.yml', '.github/workflows/synthetic.yml', '.github/workflows/linux-native.yml', 'README.md', 'LICENSE', 'THIRD_PARTY.md', 'dependencies.json'}
SOURCE_SUFFIXES = {'.c', '.cpp', '.h', '.hlsl', '.inc', '.py', '.ps1', '.cmd', '.cmake', '.patch', '.cs', '.manifest', '.rc'}
PATTERNS = {
    'personal Windows path': re.compile(rb'[A-Za-z]:[\\/]+Users[\\/]+', re.I),
    'GitHub credential': re.compile(rb'(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})'),
    'private key': re.compile(rb'-----BEGIN (?:RSA |OPENSSH |EC )?PRIVATE KEY-----'),
}

def snapshot(root, mode):
    # Capture immutable object IDs once, or read each development file once.
    if mode == 'release':
        revision = git(root, 'rev-parse', 'HEAD').decode().strip()
        if git(root, 'status', '--porcelain', '--untracked-files=all'):
            raise ValueError('Release packaging needs a clean checkout. Use --development for local work.')
        listing = git(root, 'ls-tree', '-rz', revision)
    elif mode in ('development','index'):
        revision = None
        listing = git(root, 'ls-files', '--stage', '-z')
    else:
        raise ValueError('Unknown source selection')
    entries = {}
    for record in listing.decode().split('\0'):
        if not record:
            continue
        meta,name = record.split('\t',1)
        kind,middle,last = meta.split()
        if kind not in ('100644','100755') or (mode != 'release' and last != '0'):
            raise ValueError('Unsupported link, submodule or unresolved source: '+name)
        entries[name] = last if mode == 'release' else middle
    if mode == 'development':
        for name in git(root,'ls-files','--others','--exclude-standard','-z').decode().split('\0'):
            if name:
                entries[name] = None
    files = {}
    failures = []
    seen = set()
    for name in sorted(entries):
        if '\\' in name or ':' in name or name.casefold() in seen:
            raise ValueError('Ambiguous source path: '+name)
        seen.add(name.casefold())
        path = Path(name)
        if path.parts[0] not in ALLOWED_TOP and name not in ALLOWED_ROOT:
            failures.append([name, 'not in publication source directories'])
        if path.parts[0] in {'native','tools'} and path.suffix.lower() not in SOURCE_SUFFIXES and path.name != 'CMakeLists.txt':
            failures.append([name,'not a source file'])
        if path.parts[0] == 'profiles' and name not in {'profiles/premium-en.json','profiles/premium-jp.json','profiles/surface-materials.txt','profiles/scenario3-jp-v1_001.json','profiles/usa-v1.001.json','profiles/scenario1-v25_1.json','profiles/scenario2-v24.json','profiles/scenario3-v25_1.json','profiles/scenario3-v25_1-clean-049666dd.json','profiles/scenario2-v25_1-upgrade.json','profiles/scenario2-supplied-v1003.json','profiles/scenario2-v25_1-v1_003.json','profiles/scenario2-v25_1-v2_000.json','profiles/scenario3-v25_1-redump.json','profiles/scenario1-v25_1-addons.json','profiles/scenario2-v25_1-addons-v1_003.json','profiles/scenario2-v25_1-addons-v2_000.json','profiles/scenario3-v25_1-addons-redump.json'}:
            failures.append([name,'unreviewed generation profile'])
        if path.parts[0] == 'desktop' and name not in {'desktop/dependencies.json','desktop/posix-dependencies.json','desktop/launcher.manifest'} and path.suffix not in {'.py','.cs'}:
            failures.append([name,'not desktop application source'])
        if path.parts[0] == 'docs' and name not in {'docs/BUILDING.md','docs/USAGE.md','docs/DEVELOPMENT.md','docs/DESKTOP.md','docs/POSIX.md','docs/release-v0.8.0.md','docs/release-v0.9.0.md','docs/release-v0.9.1.md','docs/pr-review-2026-11.md'}:
            failures.append([name,'local history or unreviewed documentation'])
        if path.suffix.lower() in FORBIDDEN or any(x in {'.local','research','sessions','captures','generated','build','data','extract'} for x in path.parts):
            failures.append([name, 'game/build/debug artifact path'])
        if mode == 'development':
            local = root/path
            if not local.is_file() or local.resolve() != local or local.is_symlink():
                raise ValueError('Missing or redirected source: '+name)
            data = local.read_bytes()
        else:
            data = git(root,'cat-file','blob',entries[name])
        if name == 'profiles/surface-materials.txt':
            keys = data.splitlines()
            if not keys or keys != sorted(set(keys)) or any(not re.fullmatch(rb'[0-9a-f]{16}', key) for key in keys):
                failures.append([name, 'invalid surface fingerprint metadata'])
        if b'\0' in data:
            failures.append([name, 'binary file'])
        if len(data) > 2_000_000:
            failures.append([name, 'unexpectedly large source file'])
        for label, pattern in PATTERNS.items():
            if pattern.search(data):
                failures.append([name,label])
        files[name] = data
    report = dict(passed=bool(files) and not failures,files=len(files),failures=failures,
                  mode=mode,revision=revision,
                  scope='Selected source only; excluded local fixtures were not read or uploaded.')
    return files, report


def write_snapshot(app, files):
    app.mkdir(parents=True)
    for name,data in files.items():
        target = app/name
        target.parent.mkdir(parents=True,exist_ok=True)
        with target.open('xb') as output:
            output.write(data)


def package_source(root, app, development):
    files, report = snapshot(root, 'development' if development else 'release')
    if not report['passed']:
        raise ValueError('Source verification failed: '+str(report['failures'][:5]))
    write_snapshot(app, files)
    report['sha256'] = {name:hashlib.sha256(data).hexdigest() for name,data in files.items()}
    return report


def package_dependencies(root, app, upstream, report):
    local = app/'.local'
    local.mkdir()
    spec = upstream['runtime']
    runtime = package_runtime(root/'.local'/spec['directory'], spec['commit'],
                              app/'tools/runtime-diagnostics.patch', local/'saturn-recomp')
    report['runtime_commit'] = spec['commit']
    report['sha256'].update({'.local/saturn-recomp/'+k:v for k,v in runtime.items()})
    spec = upstream['controllers']
    db = root/'.local'/spec['directory']
    if git(db,'rev-parse','HEAD').decode().strip() != spec['commit']:
        raise ValueError('Unexpected controller database revision')
    report['controller_commit'] = spec['commit']
    target = local/'controllerdb'
    target.mkdir()
    for name in ('gamecontrollerdb.txt','LICENSE'):
        data = git(db,'show',spec['commit']+':'+name)
        (target/name).write_bytes(data)
        report['sha256']['.local/controllerdb/'+name] = hashlib.sha256(data).hexdigest()


def verify_payload(app, report, inventory):
    # Both package inventories are relative to the directory containing payload.
    if any(path.is_symlink() for path in app.rglob('*')):
        raise ValueError('Unexpected link in packaged source')
    prefix = 'payload/app/'
    actual = {k[len(prefix):]:v for k,v in inventory.items() if k.startswith(prefix)}
    if actual != report['sha256']:
        raise ValueError('Packaged sources differ from verified snapshot')
