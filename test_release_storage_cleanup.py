"""Safety checks for destructive release-storage retention."""
import unittest
from unittest.mock import patch
from tools import cleanup_release_storage as cleanup
from tools.cleanup_release_storage import artifact_plan, release_plan


def release(n, **kwargs):
    return dict(id=n, tag_name=f'app-v1.1.{n}', draft=False, prerelease=False, **kwargs)


def artifact(n, run, name='galaxy-reset-v8'):
    return dict(id=n, name=name, expired=False, created_at=f'2026-11-{n:02d}T00:00:00Z',
                workflow_run={'id': run})


class RetentionTests(unittest.TestCase):
    def test_keep_latest_semantic_version_regardless_of_api_order(self):
        self.assertEqual(release_plan([release(9), release(11), release(10)],
                                     'app-v1.1.11', 'app-v1.1.11'), [release(10), release(9)])

    def test_only_release_is_never_deleted(self):
        self.assertEqual(release_plan([release(31)], 'app-v1.1.31', 'app-v1.1.31'), [])

    def test_ignore_drafts_prereleases_and_other_release_series(self):
        draft = release(50); draft['draft'] = True
        preview = release(51); preview['prerelease'] = True
        other = release(1); other['tag_name'] = 'windows-v1.1.1'
        self.assertEqual(release_plan([draft, preview, other, release(3), release(2), release(1)],
                                     'app-v1.1.3', 'app-v1.1.3'), [release(2), release(1)])

    def test_old_version_exe_publish_does_not_prune_releases(self):
        self.assertEqual(release_plan([release(3), release(2), release(1)],
                                     'app-v1.1.3', 'app-v1.1.1'), [])

    def test_inconsistent_latest_fails_closed(self):
        with self.assertRaises(ValueError):
            release_plan([release(3), release(2)], 'app-v1.1.2', 'app-v1.1.2')

    def test_keep_newest_good_per_type_and_skip_active_and_future_builds(self):
        artifacts = [artifact(1, 1), artifact(2, 2), artifact(3, 3), artifact(4, 4),
                     artifact(5, 5), artifact(6, 6),
                     artifact(2, 2, 'galaxy-reset-debug-apk'), artifact(1, 1, 'other')]
        runs = {n: dict(status='completed', conclusion='success') for n in range(1, 7)}
        runs[4] = dict(status='in_progress', conclusion=None)
        runs[5] = dict(status='completed', conclusion='failure')
        deleted = artifact_plan(artifacts, runs, 3, '2026-11-05T00:00:00Z')
        self.assertEqual([a['id'] for a in deleted], [5, 2, 1])

    def test_current_publishing_run_counts_as_success(self):
        runs = {1: dict(status='completed', conclusion='success'),
                2: dict(status='in_progress', conclusion=None)}
        self.assertEqual(artifact_plan([artifact(1, 1), artifact(2, 2)], runs,
                                      2, '2026-11-03T00:00:00Z'), [artifact(1, 1)])

    def test_versioned_exe_artifacts_share_retention_with_legacy_name(self):
        artifacts = [artifact(1, 1), artifact(2, 2, 'galaxy-reset-windows-1.1.31'),
                     artifact(3, 3, 'galaxy-reset-windows-1.1.32'),
                     artifact(1, 1, 'galaxy-reset-windows-unrelated')]
        runs = {n: dict(status='completed', conclusion='success') for n in (1, 2, 3)}
        self.assertEqual(artifact_plan(artifacts, runs, 3, '2026-11-04T00:00:00Z'), artifacts[1::-1])

    def test_failed_versioned_exe_does_not_replace_good_legacy_build(self):
        artifacts = [artifact(1, 1), artifact(2, 2, 'galaxy-reset-windows-1.1.32')]
        runs = {1: dict(status='completed', conclusion='success'),
                2: dict(status='completed', conclusion='failure')}
        self.assertEqual(artifact_plan(artifacts, runs, 99, '2026-11-03T00:00:00Z'), [artifacts[1]])

    def test_completed_concurrent_build_replaces_old_artifact_without_being_deleted(self):
        runs = {n: dict(status='completed', conclusion='success') for n in (1, 2)}
        self.assertEqual(artifact_plan([artifact(1, 1), artifact(2, 2)], runs,
                                      99, '2026-11-01T12:00:00Z'), [artifact(1, 1)])

    def test_active_concurrent_build_does_not_replace_old_good_artifact(self):
        runs = {1: dict(status='completed', conclusion='success'),
                2: dict(status='in_progress', conclusion=None)}
        self.assertEqual(artifact_plan([artifact(1, 1), artifact(2, 2)], runs,
                                      99, '2026-11-01T12:00:00Z'), [])

    def test_apply_refuses_unpublished_release_before_any_delete(self):
        draft = release(3); draft.update(draft=True, assets=[])
        with patch.dict('os.environ', GITHUB_REPOSITORY='owner/repo', GITHUB_RUN_ID='3'), \
                patch('sys.argv', ['cleanup', '--tag', 'app-v1.1.3', '--apply']), \
                patch.object(cleanup, 'api', side_effect=[{'created_at': '2026-11-03'}, draft]) as api:
            with self.assertRaises(ValueError):
                cleanup.main()
            self.assertTrue(all(len(call.args) == 1 for call in api.call_args_list))

    def test_dry_run_never_deletes(self):
        current = dict(created_at='2026-11-03T00:00:00Z')
        published = release(3)
        published['assets'] = [{'name': n} for n in
                               ('galaxy-reset.apk', 'galaxy-reset-update.json')]
        with patch.dict('os.environ', GITHUB_REPOSITORY='owner/repo', GITHUB_RUN_ID='3'), \
                patch('sys.argv', ['cleanup', '--tag', 'app-v1.1.3']), \
                patch.object(cleanup, 'api', side_effect=[current, published, published]) as api, \
                patch.object(cleanup, 'pages', side_effect=[[release(3), release(2), release(1)], []]), \
                patch('builtins.print'):
            cleanup.main()
            self.assertTrue(all(len(call.args) == 1 for call in api.call_args_list))


if __name__ == '__main__':
    unittest.main()
