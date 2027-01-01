import contextlib
import io
import json
import os
import shutil
from pathlib import Path
import platform
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'desktop'))
import prepare
import prepare_posix

OK = 'stopped (VBlank limit) after 120 VBlanks, 2 s\n'


class StartupTests(unittest.TestCase):
    def simulate(self, message, mode='windows', fail_phase=None):
        with tempfile.TemporaryDirectory() as tmp, contextlib.ExitStack() as stack:
            root = Path(tmp)
            work = root/'game'
            payload = root/'payload'
            payload.mkdir()
            arch = {'AMD64':'x86_64','arm64':'aarch64'}.get(platform.machine(), platform.machine())
            (payload/'package.json').write_text(json.dumps(dict(build_id='sample', version='1',
                platform=sys.platform, arch=arch)))
            cue = root/'fake.cue'
            cue.touch()
            posix = mode == 'posix'
            compatibility = mode == 'compatibility'
            build = work/'build-desktop-sample-test'
            active = build/('saturn' if posix else 'saturn.exe')
            if not compatibility:
                build.mkdir(parents=True)
                active.write_bytes(b'original')
                (work/'native-build.txt').write_text(build.name)
                (work/'experimental-backup.bin').write_bytes(b'live')
                prior = {'game.json':b'{"disc_content_sha256":"abc"}',
                         'desktop-ready.json':b'{"build_id":"previous"}',
                         'gamecontrollerdb.txt':b'old db','run-native.ps1':b'previous helper'}
                for name, data in prior.items():
                    (work/name).write_bytes(data)
                previous = work/'preparation/sample-test/boot-check'
                previous.mkdir(parents=True)
                (previous.parent/'setup.log').write_bytes(b'previous evidence')
                (work/'experimental-backup.bin.cartridge').write_bytes(b'cart')
                (work/'replay-checkpoints').mkdir()
                (work/'replay-checkpoints/latest.txt').write_bytes(b'checkpoint')
                (previous/'run.log').write_text(OK)
            profile = dict(id='test', title='Test', scenario=4, disc_content_sha256='abc', content_sha256='abc')
            def run(command, env, log, phase, **kwargs):
                stage = Path(log.name).parent
                if phase == fail_phase and phase != 'build':
                    raise RuntimeError('injected '+phase)
                if phase == 'inventory':
                    (stage/'revision.json').write_text(json.dumps(dict(profile='test.json',
                        disc_content_sha256='abc', compatibility_candidate=False)))
                elif phase == 'emission':
                    (stage/'emission.json').write_text('{"static_findings":{}}')
                elif phase == 'build':
                    target = command[2]
                    target.mkdir(exist_ok=True)
                    (target/active.name).write_bytes(b'candidate')
                    (target/'controller_setup.exe').write_bytes(b'controller')
                    if fail_phase == 'build':
                        raise RuntimeError('injected build')
                elif phase == 'boot-check' and message is not None:
                    with command[command.index('--log')+1].open('a') as f:
                        f.write(message)
            for module in (prepare,prepare_posix):
                stack.enter_context(patch.object(module,'PAYLOAD',payload))
            stack.enter_context(patch.object(prepare,'PACKAGE',root/'package'))
            stack.enter_context(patch.object(prepare_posix,'package_root',return_value=root/'package'))
            stack.enter_context(patch.object(prepare_posix,'lock',return_value=contextlib.nullcontext()))
            stack.enter_context(patch.object(prepare,'ensure_game_stopped'))
            stack.enter_context(patch.object(prepare,'disc_revision',return_value=profile))
            stack.enter_context(patch.object(prepare,'run',side_effect=run))
            copyfile, replace = shutil.copyfile, os.replace
            def copy(src, dst, **kwargs):
                self.assertTrue(Path(dst).is_relative_to(work))
                if fail_phase == 'helper' and Path(dst).name == 'gamecontrollerdb.txt':
                    raise OSError('injected helper')
                if not Path(src).is_relative_to(work):
                    Path(dst).write_bytes(b'packaged helper')
                else:
                    return copyfile(src,dst,**kwargs)

            def publish(src,dst):
                if fail_phase and dst == work/fail_phase:
                    raise OSError('injected '+fail_phase)
                replace(src,dst)
            stack.enter_context(patch.object(prepare.shutil,'copyfile',side_effect=copy))
            stack.enter_context(patch.object(os,'replace',side_effect=publish))
            stack.enter_context(patch.object(prepare.shutil,'copytree'))
            stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
            try:
                if posix:
                    prepare_posix.prepare(cue, work, 4)
                else:
                    prepare.prepare(cue, work, 4, compatibility_test=compatibility)
            except (RuntimeError,OSError):
                self.assertFalse((work/'compatibility-result.json').exists())
                if not compatibility:
                    for name, data in prior.items():
                        self.assertEqual((work/name).read_bytes(), data, name)
                    self.assertFalse((work/'controller-setup.exe').exists())
                    self.assertEqual((work/'native-build.txt').read_text(),build.name)
                    self.assertEqual((work/'experimental-backup.bin').read_bytes(),b'live')

                raise
            finally:
                if not compatibility:
                    self.assertEqual(active.read_bytes(),b'original')
                    self.assertEqual((previous.parent/'setup.log').read_bytes(),b'previous evidence')
                    self.assertEqual((work/'experimental-backup.bin.cartridge').read_bytes(),b'cart')
                    self.assertEqual((work/'replay-checkpoints/latest.txt').read_bytes(),b'checkpoint')
            if not compatibility:
                selected = (work/'native-build.txt').read_text()
                self.assertNotEqual(selected,build.name)
                self.assertEqual((work/selected/active.name).read_bytes(),b'candidate')
                ready = json.loads((work/'desktop-ready.json').read_text())
                self.assertEqual(ready['build_directory'],selected)
                self.assertEqual(ready['executable_sha256'],prepare.sha(work/selected/active.name))
            self.assertTrue((work/('compatibility-result.json' if compatibility else 'desktop-ready.json')).exists())

    def test_reserve_selected_and_incomplete_attempts(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            (work/'native-build.txt').write_text('build-desktop-demo')
            (work/'preparation/demo-2').mkdir(parents=True)
            (work/'build-desktop-demo-3').mkdir()
            for suffix in ('4','5'):
                stage, build = prepare.candidate_paths(work,'demo')
                self.assertEqual(build.name, 'build-desktop-demo-'+suffix)
                self.assertEqual(stage.name, 'demo-'+suffix)
            with self.assertRaises(ValueError):
                prepare.candidate_paths(work,'../escape')

    def test_nonzero_exit_still_fails(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(prepare.subprocess, 'Popen') as proc:
            proc.return_value.stdout = iter([])
            proc.return_value.wait.return_value = 1
            with self.assertRaisesRegex(RuntimeError, 'boot-check'):
                prepare.check_startup('saturn', 'fake.cue', Path(tmp), 120, {}, io.StringIO())

    def test_endpoint(self):
        for mode in ('windows','posix','compatibility'):
            with self.subTest(mode=mode):
                self.simulate(OK, mode)

    def test_invalid_startup(self):
        for mode in ('windows','posix','compatibility'):
            for message in (None,'stopped (exit to the system) after 120 VBlanks',OK.replace('120','119'),
                            OK.replace('120','121'),OK.replace('VBlanks','VBlanksX'), OK+'FATAL error',OK+'stopped (reset) after 1 VBlanks'):
                with self.subTest(mode=mode,message=message), self.assertRaisesRegex(RuntimeError,'Startup'):
                    self.simulate(message, mode)

    def test_install_failure_preserves_helpers_metadata_and_selector(self):
        for mode in ('windows','posix'):
            for phase in ('helper','game.json','desktop-ready.json','native-build.txt'):
                with self.subTest(mode=mode,phase=phase), self.assertRaisesRegex(OSError,'injected '+phase):
                    self.simulate(OK,mode,phase)

    def test_same_key_failures_preserve_previous_installation(self):
        for mode in ('windows','posix'):
            for phase in ('generate','configure','build','boot-check'):
                with self.subTest(mode=mode,phase=phase), self.assertRaisesRegex(RuntimeError,'injected '+phase):
                    self.simulate(OK,mode,phase)
