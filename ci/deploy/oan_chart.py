"""Verify the approved archive without extracting or resolving dependencies."""
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tarfile

import yaml


# One pin file per environment. Dev keeps oan-chart.json; the others are oan-chart-<environment>.json.
ENVIRONMENTS = ('dev', 'staging', 'prod')


def profile(environment=None, *, use_built=True):
    """The pin of the requested environment (default: DELIVERY_ENVIRONMENT, else dev)."""
    environment = environment or os.environ.get('DELIVERY_ENVIRONMENT') or 'dev'
    if environment not in ENVIRONMENTS:
        raise ValueError('No OAN chart pin for this environment')
    # A develop build deploys the chart it packaged itself (ci/deploy/package_chart.py), with that chart's own pin.
    built = os.environ.get('OAN_BUILT_CHART_PIN')
    if use_built and built and environment == 'dev':
        return json.loads(Path(built).read_text(encoding='utf-8'))
    name = 'oan-chart.json' if environment == 'dev' else 'oan-chart-%s.json' % environment
    committed = json.loads(Path(__file__).with_name(name).read_text(encoding='utf-8'))
    # A main build deploys the chart it packaged to prod (ci/pipelines/main.groovy). The ATI values still come from the
    # reviewed pin, so a values change reaches prod only through a pull request.
    if use_built and built and environment == 'prod':
        pin = json.loads(Path(built).read_text(encoding='utf-8'))
        if pin.get('environment') != 'prod':
            raise ValueError('Built chart pin is not for prod')
        return dict(pin, values=committed['values'])
    return committed


def verify(path, pin=None):
    pin = profile() if pin is None else pin
    if hashlib.sha256(Path(path).read_bytes()).hexdigest() != pin['sha256']:
        raise ValueError('OAN chart checksum mismatch')
    with tarfile.open(path, 'r:gz') as archive:
        def read(name):
            return yaml.safe_load(archive.extractfile(pin['name'] + '/' + name))
        chart = read('Chart.yaml')
        dependency = {'alias': 'registry', 'name': 'openg2p-registry',
                      'repository': 'https://openg2p.github.io/openg2p-helm',
                      'version': pin['platformVersion']}
        if (chart['name'], chart['version'], chart['appVersion'], chart['dependencies']) != (
                pin['name'], pin['version'], pin['platformVersion'], [dependency]):
            raise ValueError('Incompatible OAN chart/platform pin')
        child = read('charts/openg2p-registry/Chart.yaml')
        if child['name'] != dependency['name'] or child['version'] != pin['platformVersion']:
            raise ValueError('Incompatible packaged Registry dependency')
        # A pin that names the source it was built from must match what the archive itself records, so the
        # deployed chart traces to one farmer-registry commit and, for a staging rc, to the develop build it promoted.
        annotations = chart.get('annotations') or {}
        for field, annotation in (('sourceCommit', 'oan.org/source-commit'), ('promotedFrom', 'oan.org/promoted-from')):
            if field in pin and annotations.get(annotation) != pin[field]:
                raise ValueError('OAN chart %s does not match the pin: archive has %r, pin has %r'
                                 % (annotation, annotations.get(annotation), pin[field]))
    return pin


def require_deployable(environment):
    """Only dev, staging and prod deploy the OAN chart, and only with the pin made for that environment."""
    if environment not in ENVIRONMENTS:
        raise ValueError('Deployment blocked: the pinned OAN chart is for another environment')
    pin = profile(environment)
    if pin.get('environment') != environment:
        raise ValueError('Deployment blocked: the pinned OAN chart is for another environment')


def _semver(version):
    """Sort key of a SemVer 2.0 version: release numbers, then pre-release identifiers (a release sorts last)."""
    match = re.fullmatch(r'(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?', version or '')
    if not match:
        raise ValueError('Not a chart version: %r' % version)
    release = tuple(int(part) for part in match.group(1, 2, 3))
    if match.group(4) is None:
        return release, (1,)
    # Numeric identifiers sort numerically and before alphanumeric ones (SemVer 11.4).
    identifiers = tuple((0, int(part), '') if part.isdigit() else (1, 0, part) for part in match.group(4).split('.'))
    return release, (0, identifiers)


def require_current(environment, metadata_path):
    """An operator deploy or fresh-install never installs a chart older than the one the release runs.

    Staging follows promotions: a merge into staging installs the rc chart develop built (ci/deploy/promote-staging.sh),
    while deploy and fresh-install install the pinned chart. When the pin is older, one operator run would downgrade
    staging, so it stops here. metadata_path holds `helm get metadata -o json` of the release; empty when there is none.
    """
    pin = profile(environment)
    text = Path(metadata_path).read_text(encoding='utf-8').strip()
    if not text:
        return 'no %s release yet; the pinned %s %s may be installed' % (environment, pin['name'], pin['version'])
    running = json.loads(text)
    if running.get('chart') != pin['name']:
        raise ValueError('Deployment blocked: the release runs chart %r, the pin names %r'
                         % (running.get('chart'), pin['name']))
    if _semver(pin['version']) < _semver(running.get('version')):
        raise ValueError(
            'Deployment blocked: %s runs %s %s (platform %s), newer than the pinned %s (platform %s) in '
            'ci/deploy/oan-chart-%s.json. This action would downgrade it. Staging follows promotions; to redeploy '
            'or fresh-install, first pin the chart it runs (its rc archive and sha256 in oan-helm repository/%s/).'
            % (environment, pin['name'], running.get('version'), running.get('appVersion'), pin['version'],
               pin['platformVersion'], environment, environment))
    return 'the pinned %s %s is not older than the running %s' % (pin['name'], pin['version'], running.get('version'))


def values_url(environment):
    """The reviewed environment values file of the pinned oan-helm commit, with its checksum."""
    pin = profile('dev', use_built=False) if environment == 'dev' else profile(environment)
    values = pin.get('values') or {}
    commit, digest, path = values.get('commit', ''), values.get('sha256', ''), values.get('path', '')
    base = 'https://raw.githubusercontent.com/Centre-for-Open-Societal-Systems/oan-helm/'
    if not (re.fullmatch(r'[0-9a-f]{40}', commit) and re.fullmatch(r'[0-9a-f]{64}', digest)
            and re.fullmatch(r'environments/[a-z]+/values/[a-z-]+\.yaml', path)):
        raise ValueError('Environment values are not pinned (commit and sha256 required)')
    return base + commit + '/' + path, digest


def values_files(environment):
    """The environment's oan-helm values files in the order Helm applies them, each with its checksum.

    Prod (oan-helm environments/ati) has several: the domain, the release's web addresses, then its own values. The
    files are read at the pinned oan-helm commit, so a change in oan-helm reaches prod only through a new pin.
    """
    pin = profile(environment)
    values = pin.get('values') or {}
    commit, files = values.get('commit', ''), values.get('files') or []
    base = 'https://raw.githubusercontent.com/Centre-for-Open-Societal-Systems/oan-helm/'
    if not re.fullmatch(r'[0-9a-f]{40}', commit) or not files:
        raise ValueError('Environment values are not pinned (commit and files required)')
    result = []
    for entry in files:
        path, digest = entry.get('path', ''), entry.get('sha256', '')
        if not (re.fullmatch(r'environments/[a-z]+/values/[a-z-]+(/[a-z-]+)?\.yaml', path)
                and re.fullmatch(r'[0-9a-f]{64}', digest)):
            raise ValueError('Environment values are not pinned (path and sha256 required)')
        result.append((base + commit + '/' + path, digest))
    return result


def defaults(path, pin=None):
    pin = profile() if pin is None else pin
    verify(path, pin)
    with tarfile.open(path, 'r:gz') as archive:
        prefix = pin['name'] + '/'
        child = yaml.safe_load(archive.extractfile(prefix + 'charts/openg2p-registry/values.yaml'))
        parent = yaml.safe_load(archive.extractfile(prefix + 'values.yaml'))
    from deployment import merge
    result = {'registry': child}
    merge(result, parent)
    return result


if __name__ == '__main__':
    try:
        if sys.argv[1] == 'url':
            pin = profile()
            print(pin['repository'] + pin['name'] + '-' + pin['version'] + '.tgz')
        elif sys.argv[1] == 'values-url':
            print('%s %s' % values_url(sys.argv[2]))
        elif sys.argv[1] == 'values-files':
            for url, digest in values_files(sys.argv[2]):
                print('%s %s' % (url, digest))
        elif sys.argv[1] == 'require-current':
            try:
                print('PASS: ' + require_current(sys.argv[2], sys.argv[3]))
            except ValueError as reason:
                sys.exit('FAIL: %s' % reason)
        elif sys.argv[1] == 'require-deployable':
            require_deployable(sys.argv[2])
            print('PASS: registry promotion evidence accepted')
        elif sys.argv[1] == 'verify':
            verify(sys.argv[2])
            print('PASS: approved OAN chart archive and packaged platform')
        else:
            raise ValueError('Unknown chart action')
    except (ValueError, OSError, KeyError, tarfile.TarError, yaml.YAMLError):
        sys.exit('FAIL: missing, corrupt or incompatible approved OAN chart')
