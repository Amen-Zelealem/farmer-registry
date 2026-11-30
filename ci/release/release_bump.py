"""Prepare the release version for a develop-to-staging promotion."""

import base64
import json
import os
import re
import subprocess


VERSION = re.compile(rb'^version:[ \t]+((?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*)\.(?:0|[1-9][0-9]*))[ \t]*\r?$', re.M)


def version_line(source):
    matches = list(VERSION.finditer(source))
    if len(matches) != 1 or len(re.findall(rb'^version:', source, re.M)) != 1:
        raise ValueError('Expected one N.N.N version field')
    return matches[0]


def bump(staging, develop):
    promoted = version_line(staging).group(1)
    current = version_line(develop)
    if current.group(1) != promoted:
        return None
    major, minor, patch = map(int, promoted.split(b'.'))
    start, end = current.span(1)
    return develop[:start] + f'{major}.{minor}.{patch + 1}'.encode() + develop[end:]


def promotion(pr, repo):
    return (pr.get('state') == 'open'
            and all(pr[side]['ref'] == ref and (pr[side].get('repo') or {}).get('full_name') == repo
                    for side, ref in (('head', 'develop'), ('base', 'staging'))))


def gh(*args, payload=None):
    output = subprocess.run(['gh', 'api', *args], check=True, text=True,
                            input=None if payload is None else json.dumps(payload),
                            stdout=subprocess.PIPE).stdout
    return json.loads(output) if output.strip() else None


def main():
    repo = os.environ['GITHUB_REPOSITORY']
    number = os.environ['PROMOTION_PR']
    if not re.fullmatch(r'[1-9][0-9]*', number):
        raise ValueError('Invalid promotion PR number')
    prefix = f'repos/{repo}'
    pr = gh(f'{prefix}/pulls/{number}')
    if not promotion(pr, repo):
        print('Not an open develop-to-staging promotion.')
        return

    def ref(branch):
        return gh(f'{prefix}/git/ref/heads/{branch}')['object']['sha']

    def read_version(sha):
        return base64.b64decode(gh(f'{prefix}/contents/init.yaml?ref={sha}')['content'])

    staging = ref('staging')
    head = ref('develop')
    opened_base = os.environ.get('OPENED_BASE_SHA')
    if (pr['head']['sha'] != head or pr['base']['sha'] != staging
            or (opened_base and opened_base != staging)):
        print('Promotion branches moved; reopen the PR or dispatch against the current version.')
        return

    staged = read_version(staging)
    current = read_version(head)
    expected = os.environ.get('EXPECTED_VERSION')
    if expected:
        expected = f'version: {expected}'.encode()
        if not VERSION.fullmatch(expected):
            raise ValueError('Expected version must be N.N.N')
        staged_version = tuple(map(int, version_line(staged).group(1).split(b'.')))
        expected_version = tuple(map(int, version_line(expected).group(1).split(b'.')))
        if expected_version < staged_version:
            raise ValueError('Expected version is older than staging')
    updated = bump(expected or staged, current)
    if updated is None:
        print('Develop has a different release version; no bump needed.')
        return
    if ref('staging') != staging or not promotion(gh(f'{prefix}/pulls/{number}'), repo):
        raise RuntimeError('Promotion changed before the version bump')
    target = version_line(updated).group(1).decode()
    query = ('mutation($input: CreateCommitOnBranchInput!) {'
             ' createCommitOnBranch(input: $input) { commit { oid } } }')
    response = gh('graphql', '--input', '-', payload={'query': query, 'variables': {'input': {
        'branch': {'repositoryNameWithOwner': repo, 'branchName': 'develop'},
        'expectedHeadOid': head,
        'message': {'headline': f'chore: bump release version to {target}', 'body': f'Prepare staging promotion #{number}.'},
        'fileChanges': {'additions': [{'path': 'init.yaml', 'contents': base64.b64encode(updated).decode()}]},
    }}})
    commit = response['data']['createCommitOnBranch']['commit']['oid']
    if read_version(commit) != updated:
        raise RuntimeError('Could not verify the published version bump')
    print(f'Updated develop to {target} in {commit}.', flush=True)
    for workflow in ('checks.yml', 'build.yml'):
        if ref('develop') != commit:
            raise RuntimeError(f'Develop moved before dispatching {workflow} for {commit}')
        gh(f'{prefix}/actions/workflows/{workflow}/dispatches', '--method', 'POST',
           '--input', '-', payload={'ref': 'develop'})
    if ref('develop') != commit:
        raise RuntimeError(f'Develop moved while dispatching validation for {commit}')


if __name__ == '__main__':
    main()