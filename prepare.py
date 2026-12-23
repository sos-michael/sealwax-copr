"""Run in COPR's networked source chroot. Pin everything used in the offline build."""
import argparse
import hashlib
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import tomllib

ROOT = Path(__file__).resolve().parent
UPSTREAM = 'https://github.com/PixDevsApps/sealwax'
ASSET = 'sealwax-x86_64.pkg.tar.zst'


def validate(tag, commit, sha256, release):
    if not re.fullmatch(r'v[0-9]+\.[0-9]+\.[0-9]+', tag):
        raise ValueError('Expected a stable vX.Y.Z release')
    if not re.fullmatch('[a-f0-9]{40}', commit) or not re.fullmatch('[a-f0-9]{64}', sha256):
        raise ValueError('Invalid source revision or package digest')
    if type(release) is not int or release < 1:
        raise ValueError('Invalid RPM release')


def verify(pkg, sig, sha256, version):
    with pkg.open('rb') as f:
        if hashlib.file_digest(f, 'sha256').hexdigest() != sha256:
            raise ValueError('Package digest mismatch')
    subprocess.run(['gpgv', '--keyring', ROOT / 'sealwax-release.gpg', sig, pkg], check=True)

    def read_entry(path):
        return subprocess.check_output(['tar', '--zstd', '-xOf', pkg, path], text=True)

    info = read_entry('.PKGINFO')
    for field in ('pkgname = sealwax', 'arch = x86_64', 'license = MIT',
                  rf'pkgver = {re.escape(version)}-[0-9]+'):
        if not re.search('^' + field + '$', info, re.M):
            raise ValueError(f'Unexpected package metadata: expected {field}')
    notices = read_entry('usr/share/licenses/sealwax/THIRD-PARTY-LICENSES.txt')
    crates = notices.split('\nCrates\n\n', 1)[1].split('\n\n', 1)[0].splitlines()
    licenses = {row.split(None, 2)[2].split('  [')[0] for row in crates}
    new = licenses - set((ROOT / 'crate-licenses.txt').read_text().splitlines())
    if not licenses or new:
        raise ValueError(f'Review the current dependency licenses before publishing: {new}')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('tag')
    parser.add_argument('commit')
    parser.add_argument('sha256')
    parser.add_argument('release', type=int)
    args = parser.parse_args()
    validate(**vars(args))
    version = args.tag[1:]
    output = ROOT / 'results'
    output.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        base = Path(tmp)
        pkg = base / f'sealwax-{version}-x86_64.pkg.tar.zst'
        sig = Path(str(pkg) + '.sig')
        for target, asset in [(pkg, ASSET), (sig, ASSET + '.sig')]:
            url = f'{UPSTREAM}/releases/download/{args.tag}/{asset}'
            subprocess.run(['curl', '--fail', '--silent', '--show-error', '--location',
                            '--proto', '=https', '--retry', '3', '--max-time', '180',
                            '-o', target, url], check=True)
        verify(pkg, sig, args.sha256, version)
        # Include the complete matching source tree without executing upstream code.
        def git(*cmd):
            return subprocess.check_output(['git', *cmd], cwd=base)
        git('init', '-q')
        git('fetch', '--depth=1', '--no-tags', UPSTREAM + '.git', args.commit)
        if git('rev-parse', 'FETCH_HEAD').decode().strip() != args.commit:
            raise ValueError('Unexpected upstream commit')
        manifest = tomllib.loads(git('show', 'FETCH_HEAD:Cargo.toml').decode())
        if manifest['workspace']['package']['version'] != version:
            raise ValueError('Release and Cargo.toml versions differ')
        git('archive', '--format=tar.gz', f'--prefix=sealwax-{version}/',
            f'--output={output}/sealwax-{args.commit}.tar.gz', args.commit)
        for item in (pkg, sig, ROOT / 'sealwax-release.gpg'):
            shutil.copyfile(item, output / item.name)
    spec = (ROOT / 'sealwax.spec.in').read_text()
    for key, value in dict(vars(args), version=version).items():
        spec = spec.replace('@' + key.upper() + '@', str(value))
    (output / 'sealwax.spec').write_text(spec)


if __name__ == '__main__':
    main()
