"""Offline preparation worker for the packaged Windows application. No game data is shipped."""
import argparse
import contextlib
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

sys.dont_write_bytecode = True

APP = Path(__file__).resolve().parents[1]
PAYLOAD = APP.parent
PACKAGE = PAYLOAD.parent
sys.path.insert(0,str(APP/'tools'))
sys.path.insert(0,str(APP/'desktop'))
from disc_profile import identify
from disc_input import resolve_disc
NO_WINDOW = 0x08000000 if os.name == 'nt' else 0

def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def status(phase, message, done=0, total=0):
    print('SF3_STATUS '+json.dumps(dict(phase=phase,message=message,done=done,total=total)),flush=True)

def atomic_json(path, value):
    path = Path(path)
    temporary = path.with_suffix(path.suffix+'.part')
    temporary.write_text(json.dumps(value,indent=2)+'\n',encoding='utf-8')
    os.replace(temporary,path)

def external_work(path, package=None):
    work = Path(path).resolve()
    package = Path(PACKAGE if package is None else package).resolve()
    if work == package or package in work.parents:
        raise ValueError('Choose a game-data folder outside the application folder.')
    if any((p/'.git').exists() for p in [work,*work.parents]):
        raise ValueError('Choose a game-data folder outside source repositories.')
    return work

def build_environment(payload=PAYLOAD):
    env = {k:v for k,v in os.environ.items() if not k.startswith(('SF3_','PYTHON','CMAKE_'))}
    for k in list(env):
        if k.upper() in {'INCLUDE','LIB','LIBPATH','CC','CXX','CL','_CL_','LINK','CFLAGS','CXXFLAGS','LDFLAGS'} or k.upper().startswith(('VSCMD','VCTOOLS','WINDOWSSDK','VSINSTALL','VCINSTALL')):
            env.pop(k,None)
    windows = Path(env.get('SystemRoot',r'C:\Windows'))
    env['PATH'] = os.pathsep.join(str(x) for x in [payload/'compiler/bin',payload/'cmake/bin',payload/'ninja',windows/'System32',windows])
    env.update(PYTHONUNBUFFERED='1',NINJA_STATUS='[%f/%t] ')
    return env

def run(command, env, log, phase, cwd=None, progress=False):
    command = list(map(str,command))
    if Path(command[0]).name.lower() in {'python.exe','python3','python'}:command[1:1]=['-X','utf8','-B']
    log.write('\nCOMMAND '+json.dumps(list(map(str,command)))+'\n');log.flush()
    proc = subprocess.Popen(list(map(str,command)),env=env,cwd=cwd,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                            text=True,encoding='utf-8',errors='replace',creationflags=NO_WINDOW)
    for line in proc.stdout:
        log.write(line);log.flush()
        if progress:
            match = re.match(r'\[(\d+)/(\d+)\]',line)
            if match:status(phase,'Preparing the game for this PC...',int(match[1]),int(match[2]))
    if proc.wait():
        raise RuntimeError('Preparation stopped during '+phase+'. See the local setup log for details.')

WINDOWS_SCRIPTS = ('run-native.ps1','publish-replay-save.ps1','Launch Native SFIII.cmd',
                   'Load Replay Checkpoint.cmd','Load Native State.cmd','Controller Setup.cmd',
                   'Controller Test.cmd','Import Saturn Saves.cmd','import-saturn-save.ps1','import-saturn-save.py')


def install_target(work, name):
    # A recovery record must never be able to name saves or arbitrary paths.
    if name not in (*WINDOWS_SCRIPTS, 'controller-setup.exe', 'SDL3.dll', 'gamecontrollerdb.txt',
                    'CONTROLLER-DATABASE-LICENSE.txt', 'game.json', 'desktop-ready.json',
                    'save-import-python.txt', 'ai-packs-helper.py') and not re.fullmatch(
                        r'ai-profiles/[A-Za-z0-9_.-]+\.json', name):
        raise ValueError('Invalid installation file.')
    path = work/name
    if path.resolve() != path or path.is_symlink():
        raise ValueError('Unexpected link in installation files.')
    return path


def current_selection(work):
    selector = work/'native-build.txt'
    return selector.read_text().strip() if selector.exists() else None


def recover_install(work):
    pending = work/'preparation/pending-build.txt'
    if pending.parent.resolve() != pending.parent or pending.is_symlink():
        raise ValueError('Unexpected link in preparation directory.')
    if not pending.exists():
        return
    build = pending.read_text()
    if not re.fullmatch('build-desktop-[A-Za-z0-9_-]+',build):
        raise ValueError('Invalid interrupted build selection.')
    stage = pending.parent/build.removeprefix('build-desktop-')
    record = json.loads((stage/'activation.json').read_text(encoding='utf-8'))
    if stage.resolve() != stage or record['new_build'] != build:
        raise ValueError('Unexpected recovery directory.')
    if current_selection(work) != record['previous_build']:
        raise RuntimeError('Build selection changed. Interrupted installation needs review.')
    for name, (old, new) in reversed(record['files'].items()):
        target = install_target(work,name)
        staged = stage/'install'/name
        if staged.resolve() != staged:
            raise ValueError('Unexpected link in staged files.')
        if staged.exists():  # Still staged or already moved back.
            continue
        current = sha(target)
        if current == old:
            continue
        if current != new:
            raise RuntimeError(f'Installation file changed during recovery: {target}')
        if old is None:
            os.replace(target,staged)
        else:
            prior = stage/'previous'/name
            if prior.resolve() != prior or sha(prior) != old:
                raise RuntimeError(f'Invalid installation backup: {prior}')
            os.replace(prior,target)
    os.replace(pending,stage/'rolled-back.txt')


def publish_install(work, stage, build):
    # The pending file becomes the selector in one rename, after all helpers
    # and metadata. A killed worker leaves it for recovery under the next lock.
    selector = work/'native-build.txt'
    previous = current_selection(work)
    install = stage/'install'
    files = {}
    # Install the standalone launch guard before updating other shared files.
    for path in sorted(install.rglob('*'), key=lambda p: (p.name != 'run-native.ps1', p)):
        if path.is_dir():
            continue
        name = path.relative_to(install).as_posix()
        target = install_target(work,name)
        new = sha(path)
        old = None
        if target.exists():
            old = sha(target)
            if old == new:
                continue
            prior = stage/'previous'/name
            prior.parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(target,prior)
            if sha(prior) != old:
                raise RuntimeError(f'Installation backup failed: {target}')
        files[name] = (old,new)
    atomic_json(stage/'activation.json',dict(previous_build=previous,new_build=build.name,
                                            live_backups_replaced=False,files=files))
    pending = work/'preparation/pending-build.txt'
    selection = stage/'selection.txt'
    selection.write_text(build.name,encoding='utf-8')
    os.replace(selection,pending)
    try:
        for name in files:
            target = work/name
            target.parent.mkdir(exist_ok=True)
            os.replace(install/name,target)
        os.replace(pending,selector)
    except Exception:
        recover_install(work)
        raise


def candidate_paths(work, key):
    # Called under the folder lock. CMake embeds paths, so keep the build in place.
    if not re.fullmatch('[A-Za-z0-9_-]+', key):
        raise ValueError('Invalid build key.')
    selected = (current_selection(work) or '').casefold()
    attempt = 1
    while True:
        name = key if attempt == 1 else f'{key}-{attempt}'
        stage = work/'preparation'/name
        build = work/('build-desktop-'+name)
        if build.name.casefold() != selected and not os.path.lexists(stage) and not os.path.lexists(build):
            stage.mkdir(parents=True)
            build.mkdir()
            return stage, build
        attempt += 1


def check_startup(exe, cue, stage, frames, env, log):
    # Runtime logs append. Keep each attempt separate from previous evidence.
    smoke = Path(tempfile.mkdtemp(prefix='boot-check-', dir=stage))
    path = smoke/'run.log'
    run([exe,'--headless','--cue',cue,'--save',smoke/'backup.bin','--settings','-',
         '--vblanks',str(frames),'--out',smoke,'--log',path],env,log,'boot-check')
    text = path.read_text(encoding='utf-8', errors='replace') if path.is_file() else ''
    endpoint = f'stopped (VBlank limit) after {frames} VBlanks'
    if text.count('stopped (') != 1 or not re.search(r'\b'+re.escape(endpoint)+r'(?=,|$)', text, re.M) or 'FATAL' in text:
        raise RuntimeError(f'Startup did not reach the requested test frame cleanly. See {path}.')


def checked_disc(cue, app=APP):
    cue = Path(cue).resolve(strict=True)
    if cue.suffix.lower() != '.cue':raise ValueError('Select the CUE file beside your disc tracks.')
    sys.path.insert(0,str(app/'.local/saturn-recomp/src'))
    from saturnrecomp.disc import Disc, manifest
    disc = Disc(str(cue))
    identify(disc,manifest(disc),app/'profiles')
    return cue

def disc_revision(cue, report_dir=None, *, compatibility_test=False, redump_dat=None):
    from disc_profile import compatibility_profile, content_id, unregistered_report
    sys.path.insert(0, str(APP / '.local/saturn-recomp/src'))
    from saturnrecomp.disc import Disc, manifest
    disc = Disc(str(cue))
    contents = manifest(disc)
    try:
        return dict(identify(disc, contents)[1], disc_content_sha256=content_id(contents))
    except ValueError as error:
        if report_dir is None:raise
        report = Path(report_dir)/'unregistered-disc.json'
        dat = redump_dat or report.with_name('redump-saturn.dat')
        atomic_json(report, unregistered_report(disc, contents, redump_dat=dat if dat.is_file() else None))
        if compatibility_test:
            try:
                return dict(compatibility_profile(contents)[1], disc_content_sha256=content_id(contents))
            except ValueError as incompatibility:
                raise ValueError(str(incompatibility)+' Local identification report: '+str(report)) from incompatibility
        raise ValueError(str(error)+' Local identification report: '+str(report)) from error

@contextlib.contextmanager
def preparation_lock(work):
    # OS lock releases even after Cancel terminates the worker. The file may remain.
    if os.name != 'nt':
        import fcntl
        with (work/'preparation.lock').open('a+b') as file:
            try:fcntl.flock(file,fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:raise ValueError('Another preparation is already using this game-data folder.')
            yield
        return
    import msvcrt
    lock = (work/'preparation.lock').open('a+b')
    if lock.seek(0,2) == 0:lock.write(b'0');lock.flush()
    lock.seek(0)
    try:
        try:msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
        except OSError:raise ValueError('Another preparation is already using this game-data folder.')
        yield
    finally:lock.close()

def ensure_game_stopped(work):
    # Inspect only application processes; never modify another running installation.
    script = "$r=$env:SF3_PREPARE_WORK; Get-CimInstance Win32_Process -Filter \"Name='saturn.exe'\" | Where-Object {$_.ExecutablePath -and $_.ExecutablePath.StartsWith($r+'\\',[StringComparison]::OrdinalIgnoreCase)} | ForEach-Object {$_.ProcessId}"
    ps = Path(os.environ.get('SystemRoot',r'C:\Windows'))/'System32/WindowsPowerShell/v1.0/powershell.exe'
    result = subprocess.run([str(ps),'-NoProfile','-Command',script],env={**os.environ,'SF3_PREPARE_WORK':str(work),'PSModulePath':str(ps.parent/'Modules')},capture_output=True,text=True,creationflags=NO_WINDOW)
    if result.returncode:raise RuntimeError('Could not check for a running game. Close the game and retry.')
    if result.stdout.strip():raise ValueError('Close the game before preparing this data folder.')

def prepare(cue, work, scenario=None, *, premium_edition=None, compatibility_test=False, redump_dat=None):
    manifest = json.loads((PAYLOAD/'package.json').read_text())
    build_id = manifest['build_id']
    work = external_work(work)
    work.mkdir(parents=True,exist_ok=not compatibility_test)
    ensure_game_stopped(work)
    with preparation_lock(work):
        recover_install(work)
        status('identify','Checking your disc. Your files stay on this PC...')
        source = Path(cue).resolve(strict=True)
        with (work/'disc-input.log').open('w',encoding='utf-8') as disc_log:
            cue = resolve_disc(source,work,PAYLOAD/'chdman/chdman.exe',disc_log,status)
        profile = (disc_revision(cue, work, compatibility_test=True, redump_dat=redump_dat)
                   if compatibility_test else disc_revision(cue, work))
        if scenario is not None and profile['scenario'] != scenario:
            raise ValueError('The selected image belongs to Scenario '+str(profile['scenario'])+'. Choose that game in the launcher first.')
        if profile.get('translation_variant'):
            status('identify', 'Experimental translation match. Checking the game programs before installation...')
        if premium_edition and profile['id'] != 'premium-'+premium_edition:
            raise ValueError('Switch the Premium Disc edition to match the selected image.')
        if (work/'game.json').exists():
            previous = json.loads((work/'game.json').read_text())
            previous_content = previous.get('disc_content_sha256')
            if not previous_content:
                previous_content = disc_revision(previous['cue'])['disc_content_sha256']
            if previous_content != profile['disc_content_sha256']:
                raise ValueError('This folder belongs to another game revision. Choose a separate game-data folder to keep its saves and checkpoints safe.')
        build_key = build_id+'-'+profile['id']
        if compatibility_test:
            build_key = 'compatibility'
        elif profile['disc_content_sha256'] != profile['content_sha256']:
            build_key += '-' + profile['disc_content_sha256']
        stage, build = candidate_paths(work, build_key)
        python = PAYLOAD/'python/python.exe'
        cmake = PAYLOAD/'cmake/bin/cmake.exe'
        compiler = PAYLOAD/'compiler/bin'
        env = build_environment(PAYLOAD)
        with (stage/'setup.log').open('w',encoding='utf-8') as log:
            status('inventory','Reading your disc and preparing local game files...')
            probe = [python,APP/'tools/probe.py','--cue',cue,'--framework',APP/'.local/saturn-recomp','--out',stage]
            if compatibility_test:
                probe.append('--compatibility-test')
                if redump_dat is not None:
                    probe.extend(['--redump-dat', redump_dat])
            run(probe, env, log, 'inventory')
            status('audit','Preparing game programs...')
            revision = json.loads((stage/'revision.json').read_text())
            if revision['disc_content_sha256'] != profile['disc_content_sha256']:
                raise ValueError('Disc contents changed during preparation. Retry with the complete image.')
            profile_path = (stage/'compatibility-profile.json' if compatibility_test and revision['compatibility_candidate']
                            else APP/'profiles'/revision['profile'])
            run([python,APP/'tools/audit-modules.py','--work',stage,'--profile',profile_path,'--out',stage/'module-audit'],env,log,'audit')
            status('generate','Preparing native game code. This can take a few minutes...')
            generated = stage/'recomp-bulk'
            run([python,APP/'tools/generate.py','--framework','saturn-recomp','--work',stage,'--profile',stage/'module-audit/candidate-profile.json','--out',generated],env,log,'generate',cwd=APP)
            run([python,APP/'tools/check-module-build.py','--audit',stage/'module-audit/module-audit.json','--generated',generated,'--out',stage/'emission.json','--player'],env,log,'emission')
            status('configure','Setting up the game for this PC...')
            run([cmake,'-S',generated,'-B',build,'-G','Ninja','-DCMAKE_BUILD_TYPE=Release',
                 '-DCMAKE_C_COMPILER='+(compiler/'x86_64-w64-mingw32-clang.exe').as_posix(),
                 '-DCMAKE_CXX_COMPILER='+(compiler/'x86_64-w64-mingw32-clang++.exe').as_posix(),
                 '-DCMAKE_EXE_LINKER_FLAGS=-static','-DSATURN_VDP1_GPL=OFF',
                 '-DSATURN_RUNTIME='+(APP/'.local/saturn-recomp/runtime').as_posix(),'-DSATURN_EXTRA='+(APP/'tools/windows.cmake').as_posix(),
                 '-DCMAKE_PREFIX_PATH='+(PAYLOAD/'sdl/x86_64-w64-mingw32').as_posix(),
                 '-DSF3_PRECOMPILED_SHADERS='+(PAYLOAD/'shaders').as_posix(),
                 '-DSF3_APP_ICON='+((PAYLOAD/'app-icon.ico').as_posix() if (PAYLOAD/'app-icon.ico').is_file() else '')],env,log,'configure')
            status('build','Preparing the game for this PC...')
            run([cmake,'--build',build,'--target','saturn','controller_setup','controller_selftest','replay_checkpoint','--parallel',str(min(4,max(1,os.cpu_count() or 1)))],env,log,'build',progress=True)
            shutil.copyfile(PAYLOAD/'sdl/x86_64-w64-mingw32/bin/SDL3.dll',build/'SDL3.dll')
            status('check','Checking the prepared game...')
            frames = profile.get('boot_check_vblanks',120)
            check_startup(build/'saturn.exe', cue, stage, frames, env, log)
            if compatibility_test:
                atomic_json(work/'compatibility-result.json', dict(
                    disc_content_sha256=profile['disc_content_sha256'], mapping_profile=profile['id'],
                    scenario=profile['scenario'], boot_frames=frames,
                    experimental_mapping=revision['compatibility_candidate'],
                    static_findings=json.loads((stage/'emission.json').read_text())['static_findings'],
                    gameplay_validated=False))
                status('compatibility-complete', 'Isolated boot test passed. Gameplay validation is still pending.')
                return
            # Never copy test backups into live progress. Activate only after a successful build/check.
            status('install','Finishing setup...')
            install = stage/'install'
            install.mkdir()
            shutil.copyfile(build/'controller_setup.exe', install/'controller-setup.exe')
            shutil.copyfile(build/'SDL3.dll',install/'SDL3.dll')
            for name in WINDOWS_SCRIPTS:
                shutil.copyfile(APP/'tools'/name,install/name)
            db = APP/'.local/controllerdb'
            shutil.copyfile(db/'gamecontrollerdb.txt',install/'gamecontrollerdb.txt')
            shutil.copyfile(db/'LICENSE',install/'CONTROLLER-DATABASE-LICENSE.txt')
            atomic_json(install/'game.json',dict(cue=str(cue),source=str(source),profile_id=profile['id'], disc_content_sha256=profile['disc_content_sha256']))
            (install/'save-import-python.txt').write_text(str(python),encoding='utf-8')
            shutil.copyfile(APP/'desktop/ai_packs.py',install/'ai-packs-helper.py')
            (install/'ai-profiles').mkdir(exist_ok=True)
            for artwork_profile in (APP/'profiles').glob('*.json'):
                shutil.copyfile(artwork_profile,install/'ai-profiles'/artwork_profile.name)
            atomic_json(install/'desktop-ready.json',dict(build_id=build_id,build_directory=build.name,profile_id=profile['id'],title=profile['title'],executable_sha256=sha(build/'saturn.exe'),cue=str(cue),source=str(source),version=manifest['version']))
            publish_install(work, stage, build)
        status('ready','Ready to play.')

def main():
    p = argparse.ArgumentParser(__doc__)
    p.add_argument('--cue',type=Path,required=True);p.add_argument('--work',type=Path,required=True)
    p.add_argument('--premium-edition',choices=['jp','en'])
    p.add_argument('--scenario',type=int,choices=[1,2,3,4])
    p.add_argument('--compatibility-test', action='store_true', help='Compile and boot in a new test folder without activating the game')
    p.add_argument('--redump-dat', type=Path, help='Local Saturn XML DAT for the compatibility test')
    a = p.parse_args()
    try:prepare(a.cue,a.work,a.scenario,premium_edition=a.premium_edition,compatibility_test=a.compatibility_test,redump_dat=a.redump_dat);return 0
    except Exception as error:
        status('error',str(error));return 1

if __name__ == '__main__':raise SystemExit(main())
