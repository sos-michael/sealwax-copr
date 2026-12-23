import unittest
from unittest.mock import Mock, patch

import weekly


class ReleaseTest(unittest.TestCase):
    def setUp(self):
        self.current = dict(tag='v1.9.4', commit='a' * 40, sha256='b' * 64, recipe='c' * 64)
        self.previous = dict(self.current, release=2)
        self.targets = {'fedora-45-x86_64'}
        self.last = dict(state='succeeded', id=81, chroots=list(self.targets))

    def decide(self, **options):
        return weekly.decision(self.current, self.targets, self.last, self.previous, **options)

    def test_new_project(self):
        self.last = self.previous = None
        self.assertEqual(self.decide(), (1, None))

    def test_duplicate_and_force(self):
        self.assertEqual(self.decide(), (None, None))
        self.assertEqual(self.decide(force=True), (3, None))

    def test_version_order(self):
        self.current['tag'] = 'v1.10.0'
        self.assertEqual(self.decide(), (1, None))
        self.current['tag'] = 'v1.8.9'
        with self.assertRaises(ValueError):
            self.decide()

    def test_pending_blocks_even_force(self):
        self.last['state'] = 'running'
        self.assertEqual(self.decide(force=True), (None, 81))

    def test_failure_retry(self):
        for state in ('failed', 'canceled', 'skipped'):
            self.last['state'] = state
            self.assertEqual(self.decide(), (3, None))

    def test_new_target_or_input_change(self):
        for field in ('commit', 'recipe', 'sha256'):
            with patch.dict(self.current, {field: 'd' * len(self.current[field])}):
                self.assertEqual(self.decide(), (3, None))
        self.targets.add('fedora-rawhide-x86_64')
        self.assertEqual(self.decide(), (3, None))

    def test_pinned_script_round_trip(self):
        script = weekly.source_script(self.previous, 'e' * 40)
        self.assertIn('e' * 40, script)
        self.assertIn('a' * 40, script)
        self.assertLess(len(script.encode()), 4000)
        client = Mock()
        client.build_proxy.get_list.return_value = [self.last]
        client.build_proxy.get_source_build_config.return_value = {'source_dict': {'script': script}}
        self.assertEqual(weekly.history(client), (self.last, self.previous))

    def test_bad_pins(self):
        for key, bad in [('tag','v1.9.4; uname'), ('commit','main'), ('sha256','bad'), ('release',0)]:
            with self.assertRaises(ValueError):
                weekly.source_script(dict(self.previous, **{key: bad}), 'e' * 40)

    @patch('weekly.github')
    def test_release_validation(self, api):
        package = dict(name=weekly.ASSET, digest='sha256:' + 'b'*64, state='uploaded')
        sig = dict(name=weekly.ASSET + '.sig', state='uploaded')
        release = dict(tag_name='v1.9.4', assets=[package, sig], draft=False, prerelease=False)
        api.side_effect = [release, dict(sha='a' * 40)]
        self.assertEqual(weekly.latest()['sha256'], 'b' * 64)
        api.side_effect = None
        for change in [dict(draft=True), dict(prerelease=True), dict(assets=[package]),
                       dict(tag_name='v1.9.4-rc1'), dict(assets=[dict(package,digest=None),sig])]:
            api.return_value = dict(release, **change)
            with self.assertRaises(ValueError):
                weekly.latest()
