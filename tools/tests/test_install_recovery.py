import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[2]/'desktop'))
import prepare
import run_posix


class PowerLoss(BaseException):
    """Bypass normal exception cleanup as if the worker were killed."""


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name).resolve()
        self.stage, self.build = prepare.candidate_paths(self.work,'test')
        self.selector = self.work/'native-build.txt'
        self.pending = self.work/'preparation/pending-build.txt'
        self.selector.write_text('build-old')
        self.prior = {'game.json':b'game', 'desktop-ready.json':b'ready',
                      'ai-profiles/profile.json':b'profile', 'gamecontrollerdb.txt':b'database'}
        self.memory = {'experimental-backup.bin':b'internal','experimental-backup.bin.cartridge':b'cart',
                       'replay-checkpoints/one/seed/backup.bin':b'seed',
                       'native-states/old/latest.satstate':b'state'}
        for name, data in {**self.prior,**self.memory}.items():
            path = self.work/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(data)
        for name in [*self.prior,'controller-setup.exe']:
            path = self.stage/'install'/name
            path.parent.mkdir(parents=True,exist_ok=True)
            path.write_bytes(b'new')

    def stop_before(self, target):
        replace = os.replace
        def interrupt(src,dst):
            if dst == target:
                raise PowerLoss()
            replace(src,dst)
        return patch.object(os,'replace',side_effect=interrupt)

    def interrupt_install(self):
        with self.stop_before(self.selector), self.assertRaises(PowerLoss):
            prepare.publish_install(self.work,self.stage,self.build)
        self.assertTrue(self.pending.exists())
        self.assertEqual(self.selector.read_text(),'build-old')

    def check_restored(self):
        for name, data in {**self.prior,**self.memory}.items():
            self.assertEqual((self.work/name).read_bytes(),data,name)
        self.assertFalse((self.work/'controller-setup.exe').exists())
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.selector.read_text(),'build-old')

    def test_interrupted_install_is_not_launchable(self):
        self.interrupt_install()
        with self.assertRaisesRegex(ValueError,'[Pp]repar'):
            run_posix.selected_build(self.work)

    def test_recovery_can_itself_be_interrupted(self):
        self.interrupt_install()
        with self.stop_before(self.work/'desktop-ready.json'), self.assertRaises(PowerLoss):
            prepare.recover_install(self.work)
        prepare.recover_install(self.work)
        prepare.recover_install(self.work)
        self.check_restored()

    def test_reprepare_recovers_before_identification(self):
        self.interrupt_install()
        (self.work/'package.json').write_text('{"build_id":"test"}')
        with patch.object(prepare,'PAYLOAD',self.work), patch.object(prepare,'ensure_game_stopped'):
            with self.assertRaises(FileNotFoundError):
                prepare.prepare(self.work/'missing.cue',self.work)
        self.check_restored()

    def test_new_install_interrupted_before_selection(self):
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp).resolve()
            stage,build = prepare.candidate_paths(work,'new')
            (stage/'install').mkdir()
            (stage/'install/game.json').write_bytes(b'game')
            with self.stop_before(work/'native-build.txt'), self.assertRaises(PowerLoss):
                prepare.publish_install(work,stage,build)
            prepare.recover_install(work)
            self.assertFalse((work/'game.json').exists())
            self.assertFalse((work/'native-build.txt').exists())

    def test_recovery_rejects_save_target(self):
        self.interrupt_install()
        record = self.stage/'activation.json'
        data = json.loads(record.read_text())
        save = self.work/'experimental-backup.bin'
        data['files'][save.name] = [None,prepare.sha(save)]
        record.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            prepare.recover_install(self.work)
        self.assertEqual(save.read_bytes(),b'internal')
        self.assertTrue(self.pending.exists())

    def test_external_edit_stops_recovery(self):
        self.interrupt_install()
        target = self.work/'game.json'
        target.write_bytes(b'edited')
        with self.assertRaisesRegex(RuntimeError,'changed'):
            prepare.recover_install(self.work)
        self.assertEqual(target.read_bytes(),b'edited')
        self.assertTrue(self.pending.exists())

    def test_changed_selector_blocks_stale_rollback(self):
        self.interrupt_install()
        self.selector.write_text('build-other')
        with self.assertRaisesRegex(RuntimeError,'selection'):
            prepare.recover_install(self.work)
        self.assertEqual(self.selector.read_text(),'build-other')
        self.assertEqual((self.work/'game.json').read_bytes(),b'new')
        self.assertTrue(self.pending.exists())

    def test_failed_backup_writes_no_live_files(self):
        with patch.object(prepare.shutil,'copy2',side_effect=OSError('disk full')):
            with self.assertRaisesRegex(OSError,'disk full'):
                prepare.publish_install(self.work,self.stage,self.build)
        self.check_restored()

    def test_failure_after_first_shared_change(self):
        with self.stop_before(self.work/'controller-setup.exe'), self.assertRaises(PowerLoss):
            prepare.publish_install(self.work,self.stage,self.build)
        self.assertEqual((self.work/'ai-profiles/profile.json').read_bytes(),b'new')
        prepare.recover_install(self.work)
        self.check_restored()

    def test_corrupt_backup_stops_recovery(self):
        self.interrupt_install()
        (self.stage/'previous/game.json').write_bytes(b'bad')
        with self.assertRaisesRegex(RuntimeError,'Invalid installation backup'):
            prepare.recover_install(self.work)
        self.assertTrue(self.pending.exists())

    def test_selector_commit_does_not_roll_back_on_retry(self):
        prepare.publish_install(self.work,self.stage,self.build)
        prepare.recover_install(self.work)
        self.assertFalse(self.pending.exists())
        self.assertEqual(self.selector.read_text(),self.build.name)
        for name,data in self.prior.items():
            self.assertEqual((self.stage/'previous'/name).read_bytes(),data)
            self.assertEqual((self.work/name).read_bytes(),b'new')
