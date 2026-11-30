"""Advance develop once after a merged staging promotion."""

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


def promotion(pr, repo, sha):
    return (bool(pr.get('merged_at')) and pr.get('merge_commit_sha') == sha
            and all(pr[side]['ref'] == ref and (pr[side].get('repo') or {}).get('full_name') == repo
                    for side, ref in (('head', 'develop'), ('base', 'staging'))))


def gh(*args, payload=None):
    return json.loads(subprocess.run(['gh', 'api', *args], check=True, text=True,
                                     input=None if payload is None else json.dumps(payload),
                                     stdout=subprocess.PIPE).stdout)


def main():
    repo = os.environ['GITHUB_REPOSITORY']
    sha = os.environ['PROMOTED_SHA']
    if not re.fullmatch(r'[0-9a-f]{40}', sha):
        raise ValueError('Invalid staging commit SHA')
    prefix = f'repos/{repo}'
    pulls = gh(f'{prefix}/commits/{sha}/pulls?per_page=100', '--paginate', '--slurp')
    if not any(promotion(pr, repo, sha) for page in pulls for pr in page):
        print('Not a merged develop-to-staging promotion.')
        return
    if not os.environ.get('RELEASE_BOT_TOKEN'):
        print('::warning::Configure FARMER_RELEASE_BOT_TOKEN to enable the develop bump.')
        return
    head = gh(f'{prefix}/git/ref/heads/develop')['object']['sha']

    def read_version(ref):
        return base64.b64decode(gh(f'{prefix}/contents/init.yaml?ref={ref}')['content'])

    updated = bump(read_version(sha), read_version(head))
    if updated is None:
        print('Develop already has a different release version; no bump needed.')
        return
    target = version_line(updated).group(1).decode()
    query = ('mutation($input: CreateCommitOnBranchInput!) {'
             ' createCommitOnBranch(input: $input) { commit { oid } } }')
    os.environ['GH_TOKEN'] = os.environ['RELEASE_BOT_TOKEN']
    response = gh('graphql', '--input', '-', payload={'query': query, 'variables': {'input': {
        'branch': {'repositoryNameWithOwner': repo, 'branchName': 'develop'},
        'expectedHeadOid': head,
        'message': {'headline': f'chore: bump release version to {target}', 'body': f'After staging promotion {sha}.'},
        'fileChanges': {'additions': [{'path': 'init.yaml', 'contents': base64.b64encode(updated).decode()}]},
    }}})
    commit = response['data']['createCommitOnBranch']['commit']['oid']
    if read_version(commit) != updated:
        raise RuntimeError('Could not verify the published version bump')
    print(f'Updated develop to {target} in {commit}.')


if __name__ == '__main__':
    main()
