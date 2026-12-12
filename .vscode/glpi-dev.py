#!/usr/bin/env python3
"""Development tasks for GLPI plugins; Python 3.9+, no Python dependencies."""
import argparse
import gettext
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
import os
from pathlib import Path
import shutil
import struct
from struct import error as struct_error
import subprocess
import sys
import tempfile
import uuid

sys.dont_write_bytecode = True
from po_compiler import compile_po

ROOT = Path(__file__).resolve().parents[1]
# Derive the key from the manifest, not from a possibly renamed checkout.
KEY = next(p.stem for p in ROOT.glob('*.xml') if (ROOT / 'locales' / (p.stem + '.pot')).is_file())
MATRIX = [('11.0.x', '8.2', 'mysql:8.0'), ('11.0.x', '8.5', 'mariadb:10.6'),
          ('12.0.x', '8.3', 'mysql:8.0'), ('12.0.x', '8.5', 'mariadb:10.11')]


def run(args, *, check=True, capture=False, cwd=ROOT):
    return subprocess.run([str(x) for x in args], cwd=cwd, check=check,
                          stdout=subprocess.PIPE if capture else None)


def executable(name):
    found = shutil.which(name)
    if found or os.name != 'nt':
        return found
    # Common Windows install locations, even before VS Code sees a new PATH.
    candidates = []
    if name == 'docker':
        candidates += [Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Docker/Docker/resources/bin/docker.exe',
                       Path(os.environ.get('LOCALAPPDATA', '')) / 'Programs/DockerDesktop/resources/bin/docker.exe']
    elif name == 'msgfmt':
        candidates += [Path(sys.executable).parent / 'msgfmt.exe',
                       Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Inkscape/bin/msgfmt.exe',
                       Path(r'C:\msys64\usr\bin\msgfmt.exe'), Path(r'C:\msys64\mingw64\bin\msgfmt.exe'),
                       Path(r'C:\msys64\ucrt64\bin\msgfmt.exe')]
    return next((str(p) for p in candidates if p.is_file()), None)


def require(name):
    path = executable(name)
    if not path:
        hint = {'docker': 'Install Docker Desktop (winget install -e --id Docker.DockerDesktop), start it in Linux containers mode and restart VS Code. Alternatively use GitHub CI for published code.',
                'php': 'Install PHP CLI and add it to PATH.', 'node': 'Install Node.js and add it to PATH.',
                'gh': 'Install GitHub CLI (winget install -e --id GitHub.cli), restart VS Code and run gh auth login.'}.get(name, 'See docs/development.md.')
        raise RuntimeError(f'{name} not found. {hint}')
    return path


def catalog(data):
    # Validate with the standard library and compare the raw message pairs,
    # including the original plural form, irrespective of hash table/endian layout.
    gettext.GNUTranslations(io.BytesIO(data))
    endian = '<' if data[:4] == b'\xde\x12\x04\x95' else '>'
    _, _, count, originals, translations = struct.unpack_from(endian + '5I', data)
    pairs = {}
    for i in range(count):
        ol, oo = struct.unpack_from(endian + '2I', data, originals + i * 8)
        tl, to = struct.unpack_from(endian + '2I', data, translations + i * 8)
        if oo + ol >= len(data) or to + tl >= len(data):
            raise ValueError('Invalid MO string offset')
        pairs[data[oo:oo + ol]] = data[to:to + tl]
    return pairs


def locales(mode):
    msgfmt = executable('msgfmt')
    files = sorted((ROOT / 'locales').glob('*.po'))
    if not files:
        raise RuntimeError('No locales/*.po files found.')
    if msgfmt:
        print(f'Compiler: GNU gettext ({msgfmt})', flush=True)
    else:
        print('Compiler: built-in UTF-8 PO compiler (no msgfmt). GNU-specific format/header checks are not performed.', flush=True)
    with tempfile.TemporaryDirectory(prefix='.msgfmt-', dir=ROOT / 'locales') as stage:
        staged = []
        for po in files:
            mo = Path(stage) / po.with_suffix('.mo').name
            print(f'\n{po.name}', flush=True)
            if msgfmt:
                run([msgfmt, '--check', '--statistics', '-o', mo, po])
            else:
                mo.write_bytes(compile_po(po))
            catalog(mo.read_bytes())  # Ensure Python can actually read the generated MO.
            staged.append((mo, po.with_suffix('.mo')))
        failed = []
        for mo, target in staged:
            try:
                equal = target.exists() and catalog(target.read_bytes()) == catalog(mo.read_bytes())
            except (OSError, ValueError, UnicodeError, IndexError, LookupError, struct_error):
                equal = False
            if mode == 'compile':
                if not equal:
                    os.replace(mo, target)
                    print(f'Updated {target.name}')
                else:
                    print(f'Unchanged {target.name}')
            elif mode == 'verify' and not equal:
                failed.append(target.name)
        if failed:
            raise RuntimeError('Missing or outdated MO: ' + ', '.join(failed) + '. Run Compile PO to MO.')
    print(f'OK: {len(files)} catalog(s) ({mode}).', flush=True)


def release():
    # The two plugins currently have no external Composer runtime packages.
    composer = json.loads((ROOT / 'composer.json').read_text(encoding='utf-8'))
    dependencies = [name for name in composer.get('require', {})
                    if name != 'php' and not name.startswith(('ext-', 'lib-'))]
    if dependencies:
        raise RuntimeError('Release needs a dependency packaging update: ' + ', '.join(dependencies))
    setup = (ROOT / 'setup.php').read_text(encoding='utf-8')
    match = re.search(r"define\s*\(\s*['\"]PLUGIN_" + re.escape(KEY.upper()) + r"_VERSION['\"]\s*,\s*['\"]([0-9][0-9A-Za-z.+-]*)['\"]\s*\)", setup)
    if not match:
        raise RuntimeError('Cannot read plugin version from setup.php.')
    version = match.group(1)
    manifest = ET.parse(ROOT / f'{KEY}.xml').getroot()
    if manifest.findtext('key') != KEY or manifest.findtext('versions/version/num') != version:
        raise RuntimeError('Plugin key or latest XML version does not match setup.php.')
    required = {'setup.php', 'hook.php', 'LICENSE', f'{KEY}.xml', 'logo.png', 'composer.json'}
    for name in sorted(required):
        if not (ROOT / name).is_file() or (ROOT / name).is_symlink():
            raise RuntimeError(f'Missing or unsafe release file: {name}')
    locales('compile')
    # Explicit runtime allowlist. Include saved local changes and newly created
    # runtime files; exclude hidden files, editor backups and development trees.
    paths = {ROOT / name for name in required}
    for directory in ('src', 'templates', 'public', 'resources'):
        folder = ROOT / directory
        if directory != 'resources' and not folder.is_dir():
            raise RuntimeError(f'Missing runtime directory: {directory}')
        if folder.is_symlink():
            raise RuntimeError(f'Symlinked runtime directory: {directory}')
        for path in folder.rglob('*'):
            rel = path.relative_to(ROOT)
            if any(part.startswith('.') for part in rel.parts) or path.suffix.lower() not in {
                    '.php', '.twig', '.css', '.js', '.png', '.jpg', '.jpeg', '.gif', '.ico', '.svg', '.webp', '.avif', '.woff', '.woff2', '.ttf', '.otf', '.json'}:
                continue
            if rel.parts[:3] == ('public', 'examples', 'sources'):
                continue  # editable design originals, not used by the plugin
            if path.is_file():
                paths.add(path)
    paths.update(po.with_suffix('.mo') for po in (ROOT / 'locales').glob('*.po'))
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    if dist.is_symlink():
        raise RuntimeError('dist must not be a symlink.')
    destination = dist / f'{KEY}-{version}.zip'
    with tempfile.TemporaryDirectory(prefix='.release-', dir=dist) as temp:
        staged = Path(temp) / destination.name
        with zipfile.ZipFile(staged, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
            for path in sorted(paths):
                rel = path.relative_to(ROOT)
                if not path.is_file() or not path.resolve().is_relative_to(ROOT) or any(p.is_symlink() for p in (path, *path.parents) if p != ROOT and p.is_relative_to(ROOT)):
                    raise RuntimeError(f'Missing or unsafe release file: {rel}')
                archive.write(path, f'{KEY}/{rel.as_posix()}')
        with zipfile.ZipFile(staged) as archive:
            if archive.testzip() is not None:
                raise RuntimeError('ZIP integrity check failed.')
            for name in archive.namelist():
                if name.endswith('.mo'):
                    catalog(archive.read(name))
        os.replace(staged, destination)
    print(f'RELEASE: {destination} ({len(paths)} files, {destination.stat().st_size:,} bytes)')
    print('Local ZIP only. No commit, tag, push or GitHub publication. CI is not run by Release.')


def snapshot(destination):
    require('git')
    # Tracked and non-ignored untracked files, including uncommitted changes;
    # do not mount the actual repository, credentials or its .git directory.
    result = run(['git', 'ls-files', '-c', '-o', '--exclude-standard', '-z'], capture=True)
    for name in set(result.stdout.decode('utf-8', errors='surrogateescape').split('\0')):
        if not name:
            continue
        relative = Path(name)
        if relative.parts[0] in {'.git', 'vendor', 'node_modules', 'var', 'dist', '.idea'}:
            continue
        if relative.name in {'.gh_token', '.env', 'composer.lock'} or relative.name.startswith('.env.'):
            continue
        src = ROOT / relative
        if src.is_symlink() or not src.is_file():
            continue
        if not src.resolve().is_relative_to(ROOT):
            raise RuntimeError(f'File outside repository: {relative}')
        dst = destination / relative
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    # git may ignore newly added local scripts if settings have not been copied yet.
    script = destination / '.vscode' / 'ci-checks.sh'
    script.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / '.vscode' / 'ci-checks.sh', script)
    # Windows checkouts may use CRLF; bash must see LF.
    script.write_bytes(script.read_bytes().replace(b'\r\n', b'\n'))


def docker_checks(selection, mode, check_name):
    docker = require('docker')
    if run([docker, 'info', '--format', '{{.ServerVersion}}'], check=False).returncode:
        raise RuntimeError('Docker daemon unavailable. Start Docker Desktop in Linux containers mode and retry.')
    chosen = MATRIX if selection == 'all' else [m for m in MATRIX if f'{m[0]}/{m[1]}' == selection]
    if not chosen:
        raise RuntimeError('Unknown GLPI/PHP combination.')
    outcomes = []
    with tempfile.TemporaryDirectory(prefix='glpi-dev-') as tmp:
        source = Path(tmp) / 'source'
        source.mkdir()
        snapshot(source)
        for glpi, php, db in chosen:
            image = f'ghcr.io/glpi-project/githubactions-glpi-apache:php-{php}-glpi-{glpi}'
            name = f'{KEY}-ci-{uuid.uuid4().hex[:12]}'
            network, dbname = name + '-net', name + '-db'
            created_network = False
            print(f'\n===== GLPI {glpi} / PHP {php} / {mode} =====', flush=True)
            try:
                args = [docker, 'run', '--rm', '--name', name, '--user', '0', '--pull', 'missing',
                        '--mount', f'type=bind,source={source},target=/snapshot,readonly']
                if mode == 'full':
                    run([docker, 'network', 'create', network])
                    created_network = True
                    run([docker, 'run', '-d', '--name', dbname, '--network', network,
                         '--network-alias', 'db', '--shm-size', '1g',
                         '-e', 'MYSQL_ALLOW_EMPTY_PASSWORD=yes', '-e', 'MYSQL_DATABASE=glpi',
                         f'ghcr.io/glpi-project/githubactions-{db}'])
                    args += ['--network', network]
                args += ['--entrypoint', '/bin/bash', image, '/snapshot/.vscode/ci-checks.sh', KEY, mode, check_name]
                status = run(args, check=False).returncode
            except subprocess.CalledProcessError as e:
                status = e.returncode
            finally:
                # Only names generated for this invocation; never touch an existing GLPI.
                for resource in ([name, dbname] if created_network else [name]):
                    subprocess.run([docker, 'rm', '-f', '-v', resource], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                if created_network:
                    subprocess.run([docker, 'network', 'rm', network], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            outcomes.append((glpi, php, status))
    print('\n===== Matrix summary =====')
    for glpi, php, status in outcomes:
        print(f'{glpi} / PHP {php}: ' + ('PASS' if status == 0 else f'FAIL ({status})'))
    return int(any(status != 0 for _, _, status in outcomes))


def quick():
    require('php')
    require('node')
    require('git')
    names = run(['git', 'ls-files', '-c', '-o', '--exclude-standard', '-z'], capture=True).stdout.decode('utf-8').split('\0')
    failed = False
    count = 0
    for name in sorted(set(names)):
        path = ROOT / name
        if not name or not path.is_file() or path.suffix not in ('.php', '.js'):
            continue
        if Path(name).parts[0] in ('vendor', 'node_modules', 'var', 'dist'):
            continue
        count += 1
        failed |= run(['php', '-l', path] if path.suffix == '.php' else ['node', '--check', path], check=False).returncode != 0
    print(f'{count} PHP/JS files checked.', flush=True)
    try:
        locales('check')
    except (RuntimeError, subprocess.CalledProcessError) as e:
        print(e, file=sys.stderr)
        failed = True
    return int(failed)


def ensure_github_auth():
    """Verify the active GitHub.com account; authenticate interactively if needed."""
    gh = require('gh')
    # Query the active account, not all saved accounts. This also verifies
    # actual API access and works with GH_TOKEN/GITHUB_TOKEN.
    probe = [gh, 'api', '--hostname', 'github.com', 'user', '--jq', '.login']

    def check_account():
        return subprocess.run(probe, cwd=ROOT, stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, text=True, errors='replace')

    print('Checking GitHub authentication...', flush=True)
    status = check_account()
    if status.returncode == 0 and status.stdout.strip():
        print(f'GitHub: authenticated as {status.stdout.strip()}', flush=True)
        return gh

    # A missing/invalid token is different from an unavailable API, a proxy
    # error or insufficient permissions. Do not start a login for those errors.
    missing_or_invalid = (status.returncode == 4 or
                          re.search(r'HTTP\s+401\b', status.stderr, re.IGNORECASE))
    if not missing_or_invalid:
        if status.stderr.strip():
            print(status.stderr.strip(), file=sys.stderr)
        raise RuntimeError('Cannot verify GitHub authentication. Check network/API access and gh auth status.')
    if os.environ.get('GH_TOKEN') or os.environ.get('GITHUB_TOKEN'):
        raise RuntimeError('GH_TOKEN or GITHUB_TOKEN is invalid. Update or unset that environment variable and retry; it overrides interactive login.')

    print('GitHub login required. Follow the instructions in the terminal and browser.', flush=True)
    # Keep stdin/stdout/stderr attached to the VS Code terminal for the device
    # flow. No token is collected or stored by this script.
    login = run([gh, 'auth', 'login', '--hostname', 'github.com', '--web'], check=False)
    if login.returncode != 0:
        raise RuntimeError(f'GitHub login failed or was cancelled (exit {login.returncode}). No workflow started.')
    status = check_account()
    if status.returncode != 0 or not status.stdout.strip():
        if status.stderr.strip():
            print(status.stderr.strip(), file=sys.stderr)
        raise RuntimeError('GitHub authentication could not be verified after login. No workflow started.')
    print(f'GitHub: authenticated as {status.stdout.strip()}', flush=True)
    return gh


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='action', required=True)
    po = sub.add_parser('locales')
    po.add_argument('mode', choices=['compile', 'check', 'verify'])
    ci = sub.add_parser('ci')
    ci.add_argument('selection', choices=['all'] + [f'{g}/{p}' for g, p, _ in MATRIX])
    ci.add_argument('--mode', choices=['static', 'full'], default='static')
    ci.add_argument('--check', choices=['all', 'lint', 'style', 'phpstan', 'psalm', 'rector', 'licence', 'twig', 'phpunit'], default='all')
    sub.add_parser('quick')
    sub.add_parser('release')
    gh = sub.add_parser('github')
    gh.add_argument('branch')
    sub.add_parser('github-watch')
    args = parser.parse_args()
    if args.action == 'locales':
        locales(args.mode)
    elif args.action == 'ci':
        if args.check == 'phpunit' and args.mode != 'full':
            parser.error('PHPUnit requires --mode full.')
        return docker_checks(args.selection, args.mode, args.check)
    elif args.action == 'release':
        release()
    elif args.action == 'quick':
        return quick()
    elif args.action == 'github':
        gh = ensure_github_auth()
        print('Remote CI checks the published branch only, not local changes.', flush=True)
        run([gh, 'workflow', 'run', 'continuous-integration.yml', '--ref', args.branch])
        run([gh, 'run', 'list', '--workflow', 'continuous-integration.yml', '--branch', args.branch, '--limit', '5'])
    elif args.action == 'github-watch':
        gh = ensure_github_auth()
        run([gh, 'run', 'watch', '--exit-status'])
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, OSError, ValueError, ET.ParseError, struct_error, subprocess.CalledProcessError) as exc:
        print(f'ERROR: {exc}', file=sys.stderr)
        sys.exit(1)
    except KeyboardInterrupt:
        sys.exit(130)
