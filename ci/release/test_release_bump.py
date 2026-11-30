import unittest
from release_bump import bump, promotion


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
    def test_only_matching_merged_same_repo_pr(self):
        repo = 'org/registry'
        pr = dict(merge_commit_sha='sha', merged_at='time',
                  head={'ref': 'develop', 'repo': {'full_name': repo}},
                  base={'ref': 'staging', 'repo': {'full_name': repo}})
        self.assertTrue(promotion(pr, repo, 'sha'))
        self.assertFalse(promotion(pr, repo, 'other'))
        self.assertFalse(promotion(dict(pr, merged_at=None), repo, 'sha'))
        self.assertFalse(promotion(dict(pr, head={'ref': 'develop', 'repo': None}), repo, 'sha'))
