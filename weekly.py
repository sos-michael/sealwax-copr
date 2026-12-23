"""Submit the latest stable Sealwax release to COPR when a build is needed."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import urllib.request

from prepare import ASSET, ROOT, validate

OWNER, PROJECT = 'grantson', 'sealwax'
REPO = 'https://github.com/sos-michael/sealwax-copr.git'
INPUTS = ('prepare.py', 'sealwax.spec.in', 'sealwax-release.gpg', 'crate-licenses.txt')
FINISHED = {'succeeded', 'failed', 'canceled', 'skipped'}
MARKER = '# sealwax-copr: '


def github(path):
    headers = {'Accept': 'application/vnd.github+json', 'User-Agent': 'sealwax-copr'}
    if os.getenv('GH_TOKEN'):
        headers['Authorization'] = 'Bearer ' + os.environ['GH_TOKEN']
    url = 'https://api.github.com/repos/PixDevsApps/sealwax/' + path
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as r:
        return json.load(r)


def latest():
    release = github('releases/latest')
    tag = release['tag_name']
    if release['draft'] or release['prerelease'] or not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
        raise ValueError('Expected a stable upstream release')
    assets = {a['name']: a for a in release['assets'] if a['state'] == 'uploaded'}
    if not {ASSET, ASSET + '.sig'} <= assets.keys():
        raise ValueError('Missing signed x86_64 package')
    digest = assets[ASSET]['digest']
    if not digest or not digest.startswith('sha256:'):
        raise ValueError('Missing package SHA256')
    commit = github('commits/' + tag)['sha']
    validate(tag, commit, digest[7:], 1)
    recipe = hashlib.sha256()
    for name in INPUTS:
        recipe.update(name.encode() + b'\0' + (ROOT / name).read_bytes() + b'\0')
    return dict(tag=tag, commit=commit, sha256=digest[7:], recipe=recipe.hexdigest())


def source_script(meta, revision):
    if not re.fullmatch('[a-f0-9]{40}', revision):
        raise ValueError('Expected a packaging commit')
    validate(meta['tag'], meta['commit'], meta['sha256'], meta['release'])
    return f"""#!/bin/bash
set -euo pipefail
{MARKER}{json.dumps(meta, sort_keys=True)}
git init -q packaging
git -C packaging fetch --depth=1 --no-tags {REPO} {revision}
git -C packaging checkout --detach {revision}
python3 packaging/prepare.py {meta['tag']} {meta['commit']} {meta['sha256']} {meta['release']}
"""


def history(client):
    # New source builds may not have a package name yet. This is a single-package project.
    builds = list(client.build_proxy.get_list(OWNER, PROJECT, pagination={'limit': 1}))
    if not builds:
        return None, None
    last = builds[0]
    cfg = client.build_proxy.get_source_build_config(last['id'])
    script = cfg.get('source_dict', {}).get('script', '')
    for line in script.splitlines():
        if line.startswith(MARKER):
            return last, json.loads(line[len(MARKER):])
    raise RuntimeError(f"Unrecognized recipe in COPR build {last['id']}. Check it before submitting.")


def decision(current, targets, last, previous, force=False):
    """Return (release number to submit, existing active build to watch)."""
    if not last:
        return 1, None
    if last['state'] not in FINISHED:
        return None, last['id']
    version = lambda tag: tuple(map(int, tag[1:].split('.')))
    if version(current['tag']) < version(previous['tag']):
        raise ValueError('Upstream version went backwards')
    if previous['tag'] != current['tag']:
        return 1, None
    if (not force and last['state'] == 'succeeded' and targets <= set(last['chroots'])
            and all(previous.get(k) == v for k, v in current.items())):
        return None, None
    return previous['release'] + 1, None


def watch(client, build_id):
    cmd = [str(Path(sys.executable).with_name('copr-cli'))]
    if os.getenv('COPR_CONFIG_FILE'):
        cmd += ['--config', os.environ['COPR_CONFIG_FILE']]
    subprocess.run(cmd + ['watch-build', str(build_id)], check=True)
    if client.build_proxy.get(build_id)['state'] != 'succeeded':
        raise RuntimeError(f'COPR build {build_id} was not successful')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--wait', action='store_true')
    parser.add_argument('--force', action='store_true')
    args = parser.parse_args()
    from copr.v3 import Client
    client = Client.create_from_config_file(os.environ.get('COPR_CONFIG_FILE'))
    current = latest()
    revision = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip()
    targets = set(client.project_proxy.get(OWNER, PROJECT)['chroot_repos'])
    stable = [c for c in targets if re.fullmatch(r'fedora-[0-9]+-x86_64', c)]
    chroot = max(stable, key=lambda c: int(c.split('-')[1]))
    print(f"Upstream {current['tag']} {current['commit']}, targets {sorted(targets)}", flush=True)
    while True:
        last, previous = history(client)
        serial, pending = decision(current, targets, last, previous, args.force)
        if not pending:
            break
        print(f'Build {pending} is still active.', flush=True)
        if not args.wait or args.dry_run:
            return
        watch(client, pending)
    if serial is None:
        print(f"Already published in build {last['id']}.")
        return
    script = source_script(dict(current, release=serial), revision)
    if args.dry_run:
        print(f'Would submit RPM release {serial}.')
        return
    build = client.build_proxy.create_from_custom(
        OWNER, PROJECT, script, script_chroot=chroot,
        script_builddeps=['git-core', 'curl', 'python3', 'gnupg2-verify', 'tar', 'zstd'],
        script_resultdir='packaging/results')
    print(f'https://copr.fedorainfracloud.org/coprs/{OWNER}/{PROJECT}/build/{build.id}/', flush=True)
    if args.wait:
        watch(client, build.id)


if __name__ == '__main__':
    main()
