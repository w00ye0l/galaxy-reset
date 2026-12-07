"""Prune published app releases and superseded CI artifacts after a successful publish."""
import argparse
import json
import os
import re
import subprocess


ARTIFACT_NAMES = {'galaxy-reset-debug-apk', 'galaxy-reset-v8'}


def api(path, method='GET'):
    result = subprocess.check_output(['gh', 'api', '--method', method, path], text=True)
    return json.loads(result) if result.strip() else None


def pages(path, key=None):
    items = []
    page = 1
    while True:
        response = api(f'{path}?per_page=100&page={page}')
        batch = response[key] if key else response
        items.extend(batch)
        if len(batch) < 100:
            return items
        page += 1


def version(release):
    match = re.fullmatch(r'app-v(\d+)\.(\d+)\.(\d+)', release['tag_name'])
    return tuple(map(int, match.groups())) if match else None


def release_plan(releases, latest_tag, published_tag):
    # An EXE upload to an older release must never prune a newer deployment.
    if published_tag != latest_tag:
        return []
    stable = [r for r in releases if version(r) is not None
              and not r['draft'] and not r['prerelease']]
    stable.sort(key=version, reverse=True)
    if not stable or stable[0]['tag_name'] != latest_tag:
        raise ValueError('Latest release must also be the highest stable app version')
    return stable[2:]


def artifact_plan(artifacts, runs, current_run_id, cutoff):
    remove = []
    for name in sorted(ARTIFACT_NAMES):
        group = sorted([a for a in artifacts if a['name'] == name and not a['expired']
                        and a['created_at'] <= cutoff],
                       key=lambda a: (a['created_at'], a['id']), reverse=True)
        # Keep the newest usable build of each type. Failed builds must not
        # replace a known good artifact; active runs may still need downloads.
        kept = False
        for artifact in group:
            run_id = artifact['workflow_run']['id']
            run = runs[run_id]
            success = run_id == current_run_id or run['conclusion'] == 'success'
            if run_id != current_run_id and run['status'] != 'completed':
                continue
            if success and not kept:
                kept = True
                continue
            remove.append(artifact)
    return remove


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--tag', required=True)
    parser.add_argument('--apply', action='store_true', help='Delete the printed cleanup plan')
    args = parser.parse_args()
    repo = os.environ['GITHUB_REPOSITORY']
    run_id = int(os.environ['GITHUB_RUN_ID'])
    base = f'repos/{repo}'
    current = api(f'{base}/actions/runs/{run_id}')
    release = api(f'{base}/releases/tags/{args.tag}')
    assets = {a['name'] for a in release['assets']}
    if (release['draft'] or release['prerelease'] or version(release) is None
            or not {'galaxy-reset.apk', 'galaxy-reset-update.json'} <= assets):
        raise ValueError('A published stable APK and update metadata are required before cleanup')
    latest = api(f'{base}/releases/latest')
    releases = release_plan(pages(f'{base}/releases'), latest['tag_name'], args.tag)
    artifacts = pages(f'{base}/actions/artifacts', 'artifacts')
    # The cutoff excludes concurrent builds created after this deployment began.
    eligible = [a for a in artifacts if a['name'] in ARTIFACT_NAMES
                and not a['expired'] and a['created_at'] <= current['created_at']]
    # Current-run artifacts are created after the cutoff but must count as the
    # newest successful build when deciding whether to retain an older EXE.
    current_artifacts = [a for a in artifacts if a['name'] in ARTIFACT_NAMES
                         and not a['expired'] and a['workflow_run']['id'] == run_id]
    candidates = {a['id']: a for a in eligible + current_artifacts}
    runs = {run_id: current}
    for artifact in candidates.values():
        other_id = artifact['workflow_run']['id']
        if other_id not in runs:
            runs[other_id] = api(f'{base}/actions/runs/{other_id}')
    # Include this run's artifacts while leaving all other post-start artifacts untouched.
    cutoff = max([current['created_at']] + [a['created_at'] for a in current_artifacts])
    obsolete = artifact_plan(list(candidates.values()), runs, run_id, cutoff)
    print(json.dumps({'apply': args.apply,
                      'delete_releases': [r['tag_name'] for r in releases],
                      'delete_artifacts': [a['id'] for a in obsolete]}, indent=2), flush=True)
    if args.apply:
        for artifact in obsolete:
            api(f'{base}/actions/artifacts/{artifact["id"]}', 'DELETE')
        for old in releases:
            # Delete release assets, preserving Git tags and source history.
            api(f'{base}/releases/{old["id"]}', 'DELETE')


if __name__ == '__main__':
    main()
