"""Synthetic CHD boundary/cache tests; no game images are included."""
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[2]/'desktop'))
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import disc_input
from disc_profile import content_id, verify_inventory, identify

class DiscInputTests(unittest.TestCase):
    def test_reported_mods_use_matching_inventory_and_boot_layout(self):
        from disc_profile import MODDED_DISCS, modded_profile_id
        expected = {
            '7f70e6dc': {117672: 'scenario1-v25_1-addons'},
            '16b0d1c3': {123940: 'scenario2-v25_1-addons-v1_003',
                         123872: 'scenario2-v25_1-addons-v2_000'},
            'e7f1e40a': {124272: 'scenario3-v25_1-addons-redump'},
        }
        for prefix, layouts in expected.items():
            identity = next(key for key in MODDED_DISCS if key.startswith(prefix))
            data, programs, _ = MODDED_DISCS[identity]
            for size, filename in layouts.items():
                manifest = {'files': {'/1ST.BIN': {'size': size}}}
                with self.subTest(filename=filename), tempfile.TemporaryDirectory() as folder, \
                     patch('disc_profile.content_id', return_value=identity), \
                     patch('disc_profile.data_track_id', return_value=data) as track, \
                     patch('disc_profile.program_candidates_id', return_value=programs) as bins:
                    path, profile = identify(None, manifest)
                    self.assertEqual(path.stem, filename)
                    Path(folder, 'manifest.json').write_text(json.dumps(manifest))
                    self.assertEqual(verify_inventory(folder, profile), manifest)
                    with self.assertRaises(ValueError):
                        verify_inventory(folder, dict(profile, id='wrong'))
                    bins.return_value = 'changed'
                    self.assertIsNone(modded_profile_id(manifest, identity))
                    bins.return_value = programs
                    track.return_value = 'changed'
                    self.assertIsNone(modded_profile_id(manifest, identity))
                    track.return_value = data
                    # Only the root boot file selects a layout.
                    nested = {'files': {'/DATA/1ST.BIN': {'size': size}}}
                    self.assertIsNone(modded_profile_id(nested, identity))
                    self.assertIsNone(modded_profile_id({'files': {}}, identity))
                    manifest['files']['/1ST.BIN']['size'] += 1
                    self.assertIsNone(modded_profile_id(manifest, identity))

    def test_chd_extracts_once_and_revalidates_cache(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'disc 測試.CHD';source.write_bytes(b'synthetic compressed data')
            tool=root/'chdman.exe';tool.touch()
            def fake(command,**kwargs):
                if command[1]=='extractcd':
                    Path(command[command.index('-o')+1]).write_text('synthetic cue')
                    Path(command[command.index('-ob')+1]).write_bytes(b'synthetic track')
                return types.SimpleNamespace(returncode=0)
            with patch.object(disc_input.subprocess,'run',side_effect=fake) as run:
                cue=disc_input.resolve_disc(source,root/'work',tool,io.StringIO(),lambda *a:None)
                self.assertEqual(run.call_count,2)
                self.assertEqual(disc_input.resolve_disc(source,root/'work',tool,io.StringIO(),lambda *a:None),cue)
                self.assertEqual(run.call_count,2)
                cue.with_name('disc.bin').write_bytes(b'changed')
                with self.assertRaisesRegex(ValueError,'cached CHD extraction changed'):
                    disc_input.resolve_disc(source,root/'work',tool,io.StringIO(),lambda *a:None)
            self.assertEqual(source.read_bytes(),b'synthetic compressed data')

    def test_failed_chd_is_never_published_as_ready(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);source=root/'bad.chd';source.touch();tool=root/'chdman.exe';tool.touch()
            with patch.object(disc_input.subprocess,'run',return_value=types.SimpleNamespace(returncode=1)):
                with self.assertRaisesRegex(ValueError,'verification or extraction failed'):
                    disc_input.resolve_disc(source,root/'work',tool,io.StringIO(),lambda *a:None)
            self.assertFalse(list((root/'work').rglob('receipt.json')))

    def test_cue_passthrough_needs_no_chd_tool(self):
        with tempfile.TemporaryDirectory() as d:
            cue=Path(d)/'disc.cue';cue.touch()
            self.assertEqual(disc_input.resolve_disc(cue,Path(d)/'work','missing',None,None),cue.resolve())

    def test_manifest_identity_detects_code_audio_and_ip_changes(self):
        original={'files':{'/BOOT':{'sha1':'synthetic','size':10}},'audio':{'02':{'sha1':'audio'}},'ip_sha1':'header'}
        for key in original:
            other={**original,key:{}}
            self.assertNotEqual(content_id(original),content_id(other))
        self.assertEqual(content_id(original),content_id(dict(reversed(list(original.items())))))

    def test_content_identity_accepts_other_track_layout_but_rejects_changed_manifest(self):
        with tempfile.TemporaryDirectory() as d:
            root=Path(d);m={'files':{'/BOOT':{'sha1':'synthetic'}}}
            (root/'manifest.json').write_text(json.dumps(m));profile={'content_sha256':content_id(m)}
            self.assertEqual(verify_inventory(root,profile),m)
            (root/'manifest.json').write_text('{}')
            with self.assertRaisesRegex(ValueError,'contents do not match'):verify_inventory(root,profile)

    def test_same_translation_product_header_does_not_confuse_scenarios(self):
        # Both translations can use SF3TRANS. Only full content identity selects
        # the profile; a plausible header or a renamed dump is insufficient.
        import types
        with tempfile.TemporaryDirectory() as d:
            root=Path(d)
            manifests=[{'files':{'/1ST.BIN':{'sha1':name,'size':64}},'audio':{},'ip_sha1':name}
                       for name in ('invented-scenario2','invented-scenario3')]
            for scenario,manifest in zip((2,3),manifests):
                (root/f'scenario{scenario}.json').write_text(json.dumps({'id':f'synthetic-{scenario}','scenario':scenario,'content_sha256':content_id(manifest)}))
            disc=types.SimpleNamespace(ip=types.SimpleNamespace(product='SF3TRANS',version='V25.1'))
            for scenario,manifest in zip((2,3),manifests):
                self.assertEqual(identify(disc,manifest,root)[1]['scenario'],scenario)
            for key in ('files','audio','ip_sha1'):
                changed={**manifests[1],key:'different contents'}
                with self.assertRaisesRegex(ValueError,'Unsupported disc contents'):identify(disc,changed,root)

    def test_product_alias_preserves_inventory_and_rejects_other_changes(self):
        import hashlib
        from disc_profile import data_track_id
        original = b'A'*32 + b'SF3TRANS  ' + b'V25.1 ' + b'B'*4000
        def inventory(raw):
            return dict(ip_sha1=hashlib.sha1(raw).hexdigest(), product=raw[32:42].decode().rstrip(),
                        version='V25.1', files={'1ST.BIN': {'size': 64}}, audio={})
        known = inventory(original)
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            profiles = root/'profiles'
            profiles.mkdir()
            for scenario in (1, 2, 3, 4):
                profile = dict(id='test', product='SF3TRANS', scenario=scenario,
                               content_sha256=content_id(known))
                if scenario == 3:
                    profile.update(data_track_sha256=data_track_id(known))
                (profiles/'test.json').write_text(json.dumps(profile))
                for label in (b'ANY-ID-123', b'          ', b'6106979   '):
                    boot = original[:32] + label + original[42:]
                    actual = inventory(boot)
                    disc = types.SimpleNamespace(ip=types.SimpleNamespace(raw=boot, product='other', version='V25.1'))
                    self.assertEqual(identify(disc, actual, profiles)[1], profile)
                    self.assertNotEqual(content_id(actual), content_id(known))
                    (root/'manifest.json').write_text(json.dumps(actual))
                    (root/'inventory-boot.bin').write_bytes(boot)
                    self.assertEqual(verify_inventory(root, profile), actual)
                    (root/'inventory-boot.bin').write_bytes(original)
                    with self.assertRaises(ValueError):
                        verify_inventory(root, profile)
                    with self.assertRaises(ValueError):
                        identify(disc, dict(actual, files={}), profiles)
                    disc.ip.raw = boot[:42] + b'X' + boot[43:]
                    with self.assertRaises(ValueError):
                        identify(disc, inventory(disc.ip.raw), profiles)

    def test_reviewed_data_track_accepts_audio_variant_only(self):
        from disc_profile import data_track_id
        from types import SimpleNamespace
        original = {'ip_sha1': 'boot', 'files': {'/1ST.BIN': {'sha1': 'code'}}, 'audio': {}}
        variant = dict(original, audio={'02': {'sha1': 'different'}})
        disc = SimpleNamespace(ip=SimpleNamespace(product='GS-9203', version='V1.001'))
        profile = dict(id='original', scenario=3, content_sha256=content_id(original),
                       data_track_sha256=data_track_id(original))
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            profiles = root/'profiles'
            profiles.mkdir()
            (profiles/'original.json').write_text(json.dumps(profile))
            self.assertEqual(identify(disc, variant, profiles)[1], profile)
            (root/'manifest.json').write_text(json.dumps(variant))
            self.assertEqual(verify_inventory(root, profile), variant)
            for changed in (dict(variant, ip_sha1='other'), dict(variant, files={})):
                with self.assertRaisesRegex(ValueError, 'Unsupported disc contents'):
                    identify(disc, changed, profiles)
            (profiles/'other.json').write_text(json.dumps(dict(profile, id='other')))
            with self.assertRaisesRegex(ValueError, 'Unsupported disc contents'):
                identify(disc, variant, profiles)

    def test_unregistered_report_distinguishes_program_changes_from_other_files(self):
        from disc_profile import compatibility_profile, program_candidates_id, unregistered_report
        from types import SimpleNamespace
        original = dict(ip_sha1='boot', product='SF3TRANS', version='V25.1',
                        files={'/1ST.BIN': {'sha1': 'code'}, '/MAP.MPD': {'sha1': 'map'}})
        disc = SimpleNamespace(ip=SimpleNamespace(describe=lambda: 'invented header'))
        profile = dict(id='reference', scenario=3, product='SF3TRANS', version='V25.1',
                       boot_header_sha1='boot', program_candidates_sha256=program_candidates_id(original))
        with tempfile.TemporaryDirectory() as directory:
            profiles = Path(directory)
            (profiles/'reference.json').write_text(json.dumps(profile))
            for filename, expected in (('/MAP.MPD', True), ('/1ST.BIN', False)):
                changed = dict(original, files={**original['files'], filename: {'sha1': 'changed'}})
                result = unregistered_report(disc, changed, profiles)
                self.assertTrue(result['profile_comparisons'][0]['boot_header_matches'])
                self.assertEqual(result['profile_comparisons'][0]['program_candidates_match'], expected)
                self.assertIn('unregistered', result['status'])
                if expected:
                    _, candidate = compatibility_profile(changed, profiles)
                    self.assertEqual(candidate['content_sha256'], content_id(changed))
                else:
                    with self.assertRaisesRegex(ValueError, 'matching boot and program files'):
                        compatibility_profile(changed, profiles)

    def test_redump_matches_data_track_at_cue_offset(self):
        import hashlib
        from disc_profile import redump_data_track
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            payload = bytes(2352)
            image = root/'data.bin'
            image.write_bytes(b'prefix' + payload + b'audio')
            track = SimpleNamespace(mode='MODE1/2352', frames=1, sector_size=2352,
                                    path=image, file_offset=6)
            disc = SimpleNamespace(data=track)
            checksum = hashlib.sha1(payload).hexdigest()
            dat = root/'redump-saturn.dat'
            dat.write_text(f'<datafile><game name="Shining Force III (Japan)">'
                           f'<rom name="Game (Track 1).bin" size="2352" sha1="{checksum}"/>'
                           f'</game><game name="Shining Force III (Other)">'
                           f'<rom name="Game (Track 2).bin" size="2352" sha1="{checksum}"/>'
                           '</game></datafile>')
            self.assertEqual(redump_data_track(disc, dat)['editions'], ['Shining Force III (Japan)'])
            track.mode = 'MODE1/2048'
            self.assertEqual(redump_data_track(disc, dat)['status'], 'raw MODE1/2352 data track required')

if __name__=='__main__':unittest.main()
