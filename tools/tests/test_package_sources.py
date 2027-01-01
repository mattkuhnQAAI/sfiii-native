"""Package evidence from invented files and optional local runtime sources."""
import json
from pathlib import Path
import shutil
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'tools'))
import package_sources as sources


def commit_fixture(root):
    # Installed packages contain no Git history. Keep the test independent
    # of the caller's checkout and configured author identity.
    sources.git(root,'-c','user.name=Test','-c','user.email=test@example.invalid',
                '-c','commit.gpgsign=false','commit','--allow-empty','-qm','fixture')


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.expected = self.root/'expected'
        (self.expected/'runtime').mkdir(parents=True)
        (self.expected/'src').mkdir()
        for name in ('LICENSE','THIRD_PARTY.md','runtime/added.h','src/tool.py'):
            (self.expected/name).write_bytes(b'original\n')
        self.local = self.root/'local'
        shutil.copytree(self.expected,self.local)

    def test_checkout_newlines(self):
        (self.local/'runtime/added.h').write_bytes(b'original\r\n')
        self.assertEqual(sources.compare_runtime(self.local,self.expected),
                         sources.compare_runtime(self.expected,self.expected))

    def test_unrelated_change(self):
        (self.local/'src/tool.py').write_bytes(b'changed\n')
        with self.assertRaisesRegex(ValueError,'src/tool.py'):
            sources.compare_runtime(self.local,self.expected)

    def test_missing_and_extra(self):
        (self.local/'runtime/added.h').rename(self.local/'runtime/extra.h')
        with self.assertRaisesRegex(ValueError,'runtime/added.h'):
            sources.compare_runtime(self.local,self.expected)
        (self.local/'runtime/added.h').write_bytes(b'original\n')
        with self.assertRaisesRegex(ValueError,'runtime/extra.h'):
            sources.compare_runtime(self.local,self.expected)

    def test_binary_is_exact(self):
        (self.local/'runtime/added.h').write_bytes(b'\0\r\n')
        (self.expected/'runtime/added.h').write_bytes(b'\0\n')
        with self.assertRaises(ValueError):
            sources.compare_runtime(self.local,self.expected)

    def test_wrong_pin(self):
        sources.git(self.local,'init','-q')
        commit_fixture(self.local)
        with self.assertRaisesRegex(ValueError,'upstream runtime revision'):
            sources.package_runtime(self.local,'0'*40,self.local/'unused',self.root/'out')

    @unittest.skipUnless((ROOT/'.local/saturn-recomp/.git').exists(),'local runtime unavailable')
    def test_reconstruction_and_stale_header(self):
        runtime = ROOT/'.local/saturn-recomp'
        commit = json.loads((ROOT/'dependencies.json').read_text())['runtime']['commit']
        patch = ROOT/'tools/runtime-diagnostics.patch'
        destination = self.root/'verified'
        files = sources.package_runtime(runtime,commit,patch,destination)
        self.assertIn('runtime/src/core/call_frames.h',files)
        self.assertIn('runtime/src/video/vdp2.cpp',files)
        self.assertEqual(files,sources.compare_runtime(destination,destination))
        stale = self.root/'stale.patch'
        raw = patch.read_bytes()
        import re
        header = re.search(rb'^index [0-9a-f]+\.\.([0-9a-f]+)',raw,re.M)
        bad = b'f' if header[1][:1] != b'f' else b'e'
        i = header.start(1)
        stale.write_bytes(raw[:i]+bad+raw[i+1:])
        self.assertNotEqual(raw,stale.read_bytes())
        with self.assertRaisesRegex(ValueError,'object IDs'):
            sources.package_runtime(runtime,commit,stale,self.root/'bad')

class SnapshotTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.root = self.base/'source'
        (self.root/'native').mkdir(parents=True)
        sources.git(self.root,'init','-q')
        self.file = self.root/'native/example.cpp'
        self.file.write_bytes(b'checked\n')
        sources.git(self.root,'add','native/example.cpp')

    def test_frozen_index(self):
        self.file.write_bytes(b'working\n')
        snapshot,report = sources.snapshot(self.root,'index')
        self.assertTrue(report['passed'])
        self.file.write_bytes(b'later\n')
        app = self.base/'app'
        sources.write_snapshot(app,snapshot)
        self.assertEqual((app/'native/example.cpp').read_bytes(),b'checked\n')

    def test_new_development_files_and_ignored_data(self):
        (self.root/'native/extra.h').write_bytes(b'extra\n')
        (self.root/'.git/info/exclude').write_text('*.bin\n')
        (self.root/'native/save.bin').write_bytes(b'private')
        snapshot,report = sources.snapshot(self.root,'development')
        self.assertTrue(report['passed'])
        self.assertEqual(sorted(snapshot),['native/example.cpp','native/extra.h'])
        self.assertEqual(len(sources.snapshot(self.root,'index')[0]),1)

    def test_refuse_invalid_source_before_copy(self):
        self.file.write_bytes(b'invalid\0')
        target = self.base/'app'
        with self.assertRaisesRegex(ValueError,'example.cpp'):
            sources.package_source(self.root,target,True)
        self.assertFalse(target.exists())

    def test_unreviewed_profile_stays_blocked(self):
        (self.root/'profiles').mkdir()
        (self.root/'profiles/unreviewed.json').write_text('{}')
        with self.assertRaisesRegex(ValueError,'unreviewed generation profile'):
            sources.package_source(self.root,self.base/'app',True)

    def test_release_refuses_dirty_checkout(self):
        commit_fixture(self.root)
        self.assertTrue(sources.snapshot(self.root,'release')[1]['passed'])
        self.file.write_bytes(b'changed')
        with self.assertRaisesRegex(ValueError,'clean'):
            sources.package_source(self.root,self.base/'app',False)

    def test_final_inventory_rejects_missing_changed_and_extra_files(self):
        app = self.base/'app'
        report = sources.package_source(self.root,app,True)
        name = 'payload/app/native/example.cpp'
        valid = {name:report['sha256']['native/example.cpp'],'payload/compiler': 'external'}
        sources.verify_payload(app,report,valid)
        for wrong in ({},{name:'different'},{**valid,'payload/app/extra':'unreviewed'}):
            with self.assertRaisesRegex(ValueError,'differ'):
                sources.verify_payload(app,report,wrong)

    def test_identical_common_source(self):
        left,right = self.base/'a',self.base/'b'
        a = sources.package_source(self.root,left,True)
        b = sources.package_source(self.root,right,True)
        self.assertEqual(a,b)
        self.assertEqual(a['mode'],'development')
        self.assertEqual((left/'native/example.cpp').read_bytes(),(right/'native/example.cpp').read_bytes())
