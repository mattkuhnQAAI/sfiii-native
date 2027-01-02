"""Translation matching must preserve the executable family and actual disc ID."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import disc_profile as dp


class TranslationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.profiles = self.root / 'profiles'
        self.profiles.mkdir()
        self.disc = SimpleNamespace(ip=SimpleNamespace(product='SF3TRANS', version='V24'))
        self.base = dict(ip_sha1='1'*40, audio={}, files={
            name: dict(size=64, sha1='a'*40) for name in (
                '/1ST.BIN', '/X1BATTLE.BIN', '/MODELS.BIN', '/X5OPEN.BIN',
                '/GFX.SPR', '/CITY.MPD', '/OTHER/X5A.BIN')})
        self.variant = json.loads(json.dumps(self.base))
        for name in ('/X5OPEN.BIN', '/GFX.SPR', '/CITY.MPD'):
            self.variant['files'][name] = dict(size=123, sha1='b'*40)
        self.key = dp.translation_layout_id(self.base)
        self.profile = dict(id='reviewed', scenario=1, content_sha256=dp.content_id(self.base))
        self.write_profile(self.profile)
        mapping = patch.dict(dp.TRANSLATION_LAYOUTS, {self.key:'reviewed'})
        mapping.start()
        self.addCleanup(mapping.stop)

    def write_profile(self, profile):
        (self.profiles / (profile['id']+'.json')).write_text(json.dumps(profile))

    def test_exact_wins_and_translation_keeps_its_identity(self):
        self.assertEqual(dp.identify(self.disc, self.base, self.profiles)[1], self.profile)
        _, selected = dp.identify(self.disc, self.variant, self.profiles)
        self.assertTrue(selected['translation_variant'])
        self.assertEqual(selected['content_sha256'], dp.content_id(self.base))
        self.assertNotEqual(selected['content_sha256'], dp.content_id(self.variant))
        (self.root/'manifest.json').write_text(json.dumps(self.variant))
        self.assertEqual(dp.verify_inventory(self.root, selected), self.variant)
        with self.assertRaises(ValueError):
            dp.verify_inventory(self.root, dict(selected, id='other'))
        exact = dict(id='explicit', scenario=1, content_sha256=dp.content_id(self.variant))
        self.write_profile(exact)
        self.assertEqual(dp.identify(self.disc, self.variant, self.profiles)[1], exact)

    def test_unknown_code_and_incomplete_inventory_are_rejected(self):
        for name in ('/1ST.BIN','/X1BATTLE.BIN','/MODELS.BIN','/OTHER/X5A.BIN','/NEW.BIN','/X5NEW.BIN'):
            with self.subTest(name=name):
                files = dict(self.variant['files'])
                files[name] = dict(size=64, sha1='c'*40)
                with self.assertRaises(ValueError):
                    dp.identify(self.disc, dict(self.variant, files=files), self.profiles)
        for name in ('/1ST.BIN','/X5OPEN.BIN','/GFX.SPR'):
            files = dict(self.variant['files'])
            del files[name]
            with self.assertRaises(ValueError):
                dp.identify(self.disc, dict(self.variant, files=files), self.profiles)
        for field,value in [('size',0),('size',True),('sha1','bad')]:
            files = dict(self.variant['files'])
            files['/X5OPEN.BIN'] = dict(files['/X5OPEN.BIN'], **{field:value})
            with self.assertRaises(ValueError):
                dp.identify(self.disc, dict(self.variant, files=files), self.profiles)
        with self.assertRaises(ValueError):
            dp.identify(self.disc, dict(self.variant, ip_sha1='f'*40), self.profiles)


class RegistryTests(unittest.TestCase):
    def test_shipped_layouts_resolve_to_registered_scenarios(self):
        profiles = {p['id']:p for _,p in dp.registered_profiles()}
        ids = set(dp.TRANSLATION_LAYOUTS.values())
        self.assertEqual({profiles[key]['scenario'] for key in ids}, {1,2,3,4})
        self.assertTrue({'premium-jp','premium-en'} <= ids)
        for key in ids:
            profile = profiles[key]
            sources = [m.get('source_file',m['file']) for m in profile['modules']]
            sources.extend(c['file'] for c in profile.get('module_containers',[]))
            for name in sources:
                self.assertTrue(name.endswith('.BIN') and not name.startswith('X5'), name)
