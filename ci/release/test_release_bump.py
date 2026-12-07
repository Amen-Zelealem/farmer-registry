import unittest
from release_bump import bump, promotion, main


class VersionTests(unittest.TestCase):
    def test_bump_preserves_comments_and_newlines(self):
        self.assertEqual(bump(b'version: 1.0.1\n', b'# note\r\nversion: 1.0.1\r\n'),
                         b'# note\r\nversion: 1.0.2\r\n')

    def test_replay_or_new_release_does_not_bump(self):
        for version in (b'1.0.2', b'2.0.0'):
            self.assertIsNone(bump(b'version: 1.0.1\n', b'version: ' + version + b'\n'))

    def test_rejects_invalid_or_duplicate_version(self):
        for source in (b'version: 1.0\n', b'version: 1.0.1\nversion: 1.0.2\n'):
            with self.assertRaises(ValueError):
                bump(b'version: 1.0.1\n', source)


class PromotionTests(unittest.TestCase):
    def setUp(self):
        self.repo = 'org/registry'
        self.head = 'a' * 40
        self.base = 'b' * 40
        self.pr = dict(state='open', number=42,
                       head={'ref': 'develop', 'sha': self.head, 'repo': {'full_name': self.repo}},
                       base={'ref': 'staging', 'sha': self.base, 'repo': {'full_name': self.repo}})

    def test_only_open_same_repo_promotion(self):
        self.assertTrue(promotion(self.pr, self.repo))
        self.assertFalse(promotion(dict(self.pr, state='closed'), self.repo))
        self.assertFalse(promotion(dict(self.pr, head={'ref': 'develop', 'repo': None}), self.repo))

    def run_bot(self, develop, staging, expected='', live_pr=None, dispatches=None):
        import base64
        from unittest.mock import patch
        calls = []
        new_sha = 'c' * 40
        pr = self.pr if live_pr is None else live_pr
        source = {self.base: staging, self.head: develop}

        def api(endpoint, *args, payload=None):
            if endpoint.endswith('/pulls/42'):
                return pr
            if endpoint.endswith('/git/ref/heads/develop'):
                return {'object': {'sha': new_sha if new_sha in source else self.head}}
            if endpoint.endswith('/git/ref/heads/staging'):
                return {'object': {'sha': self.base}}
            if endpoint.endswith('/dispatches'):
                self.assertEqual(payload, {'ref': 'develop'})
                self.assertIn(new_sha, source)
                if dispatches is not None:
                    dispatches.append(endpoint.rsplit('/', 2)[1])
                return None
            if endpoint == 'graphql':
                update = payload['variables']['input']
                self.assertEqual(update['expectedHeadOid'], self.head)
                self.assertEqual(update['branch']['branchName'], 'develop')
                addition, = update['fileChanges']['additions']
                self.assertEqual(addition['path'], 'init.yaml')
                source[new_sha] = base64.b64decode(addition['contents'])
                calls.append(source[new_sha])
                return {'data': {'createCommitOnBranch': {'commit': {'oid': new_sha}}}}
            return {'content': base64.b64encode(source[endpoint.split('ref=')[1]]).decode()}

        env = dict(GITHUB_REPOSITORY=self.repo, PROMOTION_PR='42', GH_TOKEN='test',
                   EXPECTED_VERSION=expected, OPENED_BASE_SHA='' if expected else self.base)
        with patch.dict('os.environ', env, clear=True), patch('release_bump.gh', side_effect=api):
            main()
        return calls

    def test_updates_develop_for_the_open_promotion(self):
        v = b'version: 1.0.1\n'
        self.assertEqual(self.run_bot(v, v), [b'version: 1.0.2\n'])

    def test_does_not_bump_again_when_develop_is_ahead(self):
        self.assertEqual(self.run_bot(b'version: 1.0.2\n', b'version: 1.0.1\n'), [])

    def test_manual_dispatch_prepares_existing_promotion(self):
        self.assertEqual(self.run_bot(b'version: 1.0.1\n', b'version: 1.0.0\n', '1.0.1'),
                         [b'version: 1.0.2\n'])
        self.assertEqual(self.run_bot(b'version: 1.0.2\n', b'version: 1.0.0\n', '1.0.1'), [])

    def test_does_not_write_for_closed_or_stale_promotion(self):
        v = b'version: 1.0.1\n'
        self.assertEqual(self.run_bot(v, v, live_pr=dict(self.pr, state='closed')), [])
        self.assertEqual(self.run_bot(v, v, live_pr=dict(self.pr, base=dict(self.pr['base'], sha='d' * 40))), [])

    def test_builtin_token_dispatches_both_workflows_after_bump(self):
        dispatches = []
        v = b'version: 1.0.1\n'
        self.assertEqual(self.run_bot(v, v, dispatches=dispatches),
                         [b'version: 1.0.2\n'])
        self.assertCountEqual(dispatches, ['checks.yml', 'build.yml'])

    def test_noop_does_not_dispatch_checks(self):
        dispatches = []
        self.assertEqual(self.run_bot(b'version: 1.0.2\n', b'version: 1.0.1\n',
                                      dispatches=dispatches), [])
        self.assertEqual(dispatches, [])
