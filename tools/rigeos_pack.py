#!/usr/bin/env python3
"""Pack and verify RigeOS Win miner packages (R-scripts adapter, protocol v1).

  pack    Wrap an official Windows miner release, byte-for-byte unmodified, with R-config / R-run / R-stats
          and a generated rigeos-miner.json into <miner>-rigeos-win-<version>.zip.
  verify  Check a package the way RigeOS Win Client does before it installs it. --official proves that the
          miner files are byte-identical to the official release; --public-url downloads the published GitHub
          release asset anonymously and proves it is the same file.

Examples:
  python3 tools/rigeos_pack.py pack --official miner-windows-v2.4.3.zip --official-exe pearlfortune/miner.exe \\
      --miner pfminer --version 2.4.3 --coin PEARL --coin PRL --scripts pfminer --runtime runtime.json \\
      --repo getrigeos/pfminer-rigeos-win-release --output dist
  python3 tools/rigeos_pack.py verify dist/pfminer-rigeos-win-2.4.3.zip \\
      --official miner-windows-v2.4.3.zip --official-exe pearlfortune/miner.exe \\
      --public-url https://github.com/getrigeos/pfminer-rigeos-win-release/releases/download/v2.4.3/pfminer-rigeos-win-2.4.3.zip

Only the Python standard library is used (Python 3.9 or later).
"""
import argparse
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
import zipfile

SDK_VERSION = '1.0.0'
DESCRIPTOR = 'rigeos-miner.json'
ROLES = ('config', 'run', 'stats')
HOOK_SUFFIXES = ('.cmd', '.ps1', '.wsf', '.exe')

# Limits enforced by RigeOS Win Client when it reads, validates and extracts a package.
MAX_ARCHIVE_BYTES = 128 * 1024 * 1024
MAX_FILE_BYTES = 128 * 1024 * 1024
MAX_EXPANDED_BYTES = 512 * 1024 * 1024
MAX_ENTRIES = 256  # ZIP entries, rigeos-miner.json included
MAX_DESCRIPTOR_BYTES = 1024 * 1024
MAX_ENV_ENTRIES = 32
MAX_ENV_VALUE = 8192

ID_PATTERN = re.compile(r'[a-z0-9_-]+')
VERSION_PATTERN = re.compile(r'[A-Za-z0-9][A-Za-z0-9._+\-]{0,127}')
REVISION_PATTERN = re.compile(r'(.+)-r([1-9][0-9]*)')
ARCHIVE_PATTERN = re.compile(r'([a-z0-9_-]+)-rigeos-win-([A-Za-z0-9][A-Za-z0-9._+\-]{0,127})\.zip')
OWNER_PATTERN = re.compile(r'[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})')
SHA256_PATTERN = re.compile(r'[0-9a-f]{64}')
ENV_NAME_PATTERN = re.compile(r'[A-Za-z_][A-Za-z0-9_]{0,127}')

DESCRIPTOR_FIELDS = {'schema_version', 'id', 'version', 'platform', 'adapter', 'adapter_version', 'coins',
                     'executable', 'files', 'runtime', 'worker_max_length'}
RUNTIME_FIELDS = {'hooks', 'devices_kind', 'algorithms', 'algorithm_aliases', 'wire_login', 'pool_format',
                  'pool_schemes', 'tls', 'reserved_prefixes', 'environment', 'failover'}

# Environment variables the client never lets a package set (system paths, interpreter hooks, credentials).
ENV_BLOCKED_EXACT = {'PATH', 'PATHEXT', 'COMSPEC', 'SYSTEMROOT', 'WINDIR', 'NODE_OPTIONS', 'JAVA_TOOL_OPTIONS',
                     'PERL5OPT', 'RUBYOPT', 'BASH_ENV', 'ENV', 'IFS'}
ENV_BLOCKED_PREFIXES = ('LD_', 'DYLD_', 'PYTHON', 'RIGEOS_', 'HASHMASTER_')
ENV_BLOCKED_SUBSTRINGS = ('TOKEN', 'SECRET', 'PASSWORD', 'PASSWD', 'CREDENTIAL', 'AUTH', 'API_KEY', 'PRIVATE_KEY',
                          'PROXY')

WINDOWS_DEVICE_NAMES = ({'con', 'prn', 'aux', 'nul'} | {'com%d' % n for n in range(1, 10)}
                        | {'lpt%d' % n for n in range(1, 10)})
# The client refuses the retired GOST proxy, by file name and by the Go module paths inside a binary.
RETIRED_PROXY_NAME = re.compile(r'(?:gost(?:[._-].*)?|proxy\.exe)', re.I)
RETIRED_PROXY_MODULES = (b'github.com/ginuerzh/gost', b'github.com/go-gost/')
BINARY_SUFFIXES = ('.exe', '.dll', '.pyd')

# Fixed ZIP metadata so that the same inputs give the same archive bytes on every build machine.
MEMBER_TIME = (2026, 1, 1, 0, 0, 0)
DESCRIPTOR_TIME = (1980, 1, 1, 0, 0, 0)


class PackageError(ValueError):
    """A rule violation; the message says what to fix."""


def fail(message):
    raise PackageError(message)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def canonical(value):
    """The exact bytes RigeOS tooling writes for rigeos-miner.json."""
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def casefold_key(name):
    return (name.casefold(), name)


# ---------------------------------------------------------------------------------------------------------------
# Names, versions and URLs
# ---------------------------------------------------------------------------------------------------------------

def check_path(name):
    """A relative POSIX path that is safe to create on Windows, as the client requires for every package file."""
    if not isinstance(name, str) or not name or len(name) > 230:
        fail('invalid package path %r' % (name,))
    parts = PurePosixPath(name).parts
    if '/'.join(parts) != name or name.startswith('/') or '\\' in name:
        fail('package path %r must be relative and use "/" separators' % name)
    for part in parts:
        if (part in ('.', '..') or part.endswith(('.', ' ')) or part.split('.')[0].lower() in WINDOWS_DEVICE_NAMES
                or any(ord(c) < 32 or c in ':<>"|?*' for c in part)):
            fail('package path %r is not a safe Windows path' % name)
        if RETIRED_PROXY_NAME.fullmatch(part):
            fail('package path %r names retired proxy software, which RigeOS Win Client refuses' % name)
    return parts


def check_binary(name, data):
    if name.lower().endswith(BINARY_SUFFIXES) and any(module in data for module in RETIRED_PROXY_MODULES):
        fail('%s embeds the retired GOST proxy, which RigeOS Win Client refuses' % name)


def check_miner_id(miner):
    if not isinstance(miner, str) or not ID_PATTERN.fullmatch(miner) or miner == 'custom' or 'rigeos-win' in miner:
        fail('miner id %r must use only a-z, 0-9, "_" and "-", must not be "custom" and must not contain '
             '"rigeos-win"' % (miner,))
    return miner


def official_version(text):
    """The official release version as published by the miner's own GitHub release (a leading "v" is dropped)."""
    version = text[1:] if re.match(r'v[0-9]', text or '') else text
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        fail('official version %r must start with a letter or digit and use only letters, digits, ".", "_", "+" '
             'and "-" (at most 128 characters)' % (text,))
    if REVISION_PATTERN.fullmatch(version):
        fail('official version %r already ends in -r<N>; -r<N> is reserved for R-script fixes (use --revision)'
             % version)
    return version


def split_version(version):
    """(official version, revision) of a package version; revision 0 means the first package of that release."""
    match = REVISION_PATTERN.fullmatch(version)
    return (match.group(1), int(match.group(2))) if match else (version, 0)


def archive_name(miner, version):
    return '%s-rigeos-win-%s.zip' % (miner, version)


def release_repo(miner, repo):
    """Validate <owner>/<miner>-rigeos-win-release."""
    owner, _, name = (repo or '').partition('/')
    if not OWNER_PATTERN.fullmatch(owner) or name != '%s-rigeos-win-release' % miner:
        fail('release repository must be <owner>/%s-rigeos-win-release, got %r' % (miner, repo))
    return repo


def download_url(repo, miner, version):
    """The install address for flight sheets: the release asset itself, never a mirror."""
    return 'https://github.com/%s/releases/download/v%s/%s' % (repo, version, archive_name(miner, version))


def check_public_url(url, miner, version):
    """The only valid install address: the GitHub release asset of <owner>/<miner>-rigeos-win-release, no mirror."""
    parts = urllib.parse.urlsplit(url)
    segments = [urllib.parse.unquote(s) for s in parts.path.split('/')]
    expected_tail = ['%s-rigeos-win-release' % miner, 'releases', 'download', 'v' + version,
                     archive_name(miner, version)]
    if (parts.scheme != 'https' or parts.netloc != 'github.com' or parts.query or parts.fragment
            or len(segments) != 7 or segments[0] != '' or not OWNER_PATTERN.fullmatch(segments[1])
            or segments[2:] != expected_tail):
        fail('public URL must be https://github.com/<owner>/%s/releases/download/v%s/%s with no mirror prefix, '
             'query or fragment; got %s' % (expected_tail[0], version, expected_tail[-1], url))
    return '%s/%s' % (segments[1], segments[2])


# ---------------------------------------------------------------------------------------------------------------
# runtime and rigeos-miner.json
# ---------------------------------------------------------------------------------------------------------------

def check_environment(env, where):
    if not isinstance(env, dict) or len(env) > MAX_ENV_ENTRIES:
        fail('%s must be an object with at most %d entries' % (where, MAX_ENV_ENTRIES))
    for key, value in env.items():
        upper = key.upper() if isinstance(key, str) else ''
        if (not ENV_NAME_PATTERN.fullmatch(upper) or upper in ENV_BLOCKED_EXACT
                or upper.startswith(ENV_BLOCKED_PREFIXES) or any(s in upper for s in ENV_BLOCKED_SUBSTRINGS)):
            fail('%s: variable %r is invalid or protected by the client' % (where, key))
        if not isinstance(value, str) or '\0' in value or len(value) > MAX_ENV_VALUE:
            fail('%s: value of %s must be a string of at most %d characters' % (where, key, MAX_ENV_VALUE))


def check_runtime(runtime):
    """The runtime object of rigeos-miner.json (also the content of runtime.json)."""
    if not isinstance(runtime, dict):
        fail('runtime must be a JSON object')
    unknown = set(runtime) - RUNTIME_FIELDS
    if unknown:
        fail('runtime has unknown field(s) %s; allowed: %s' % (sorted(unknown), sorted(RUNTIME_FIELDS)))
    hooks = runtime.get('hooks')
    if not isinstance(hooks, dict) or set(hooks) != set(ROLES):
        fail('runtime.hooks must name exactly the config, run and stats scripts')
    for role in ROLES:
        allowed = ['R-%s%s' % (role, suffix) for suffix in HOOK_SUFFIXES]
        if hooks[role] not in allowed:
            fail('runtime.hooks.%s must be one of %s (exact case, at the ZIP root), got %r'
                 % (role, allowed, hooks[role]))
    if runtime.get('devices_kind', 'mixed') not in ('cpu', 'gpu', 'mixed'):
        fail('runtime.devices_kind must be cpu, gpu or mixed')
    if runtime.get('failover', 'native') not in ('native', 'selectable'):
        fail('runtime.failover must be native or selectable')
    if runtime.get('wire_login', 'wallet') not in ('wallet', 'wallet.worker'):
        fail('runtime.wire_login must be wallet or wallet.worker')
    if runtime.get('pool_format', 'literal') not in ('literal', 'stratum'):
        fail('runtime.pool_format must be literal or stratum')
    if type(runtime.get('tls', False)) is not bool:
        fail('runtime.tls must be true or false')
    for field in ('pool_schemes', 'reserved_prefixes'):
        values = runtime.get(field, [])
        if not isinstance(values, list) or any(not isinstance(v, str) or not v or '\0' in v for v in values):
            fail('runtime.%s must be a list of non-empty strings' % field)
    for field in ('algorithms', 'algorithm_aliases'):
        mapping = runtime.get(field, {})
        if not isinstance(mapping, dict) or any(not isinstance(v, str) or not v for v in mapping.values()):
            fail('runtime.%s must map names to non-empty strings' % field)
    if runtime.get('environment') is not None:
        check_environment(runtime['environment'], 'runtime.environment')
    return runtime


def check_coins(coins):
    if (not isinstance(coins, list) or not coins
            or any(not isinstance(c, str) or not c.strip() or c != c.strip() for c in coins)):
        fail('coins must be a non-empty list of coin symbols')
    if len({c.upper() for c in coins}) != len(coins):
        fail('coins lists the same coin twice: %s' % coins)
    return coins


def check_descriptor(descriptor):
    """Everything the client checks in rigeos-miner.json before it trusts the package."""
    if not isinstance(descriptor, dict):
        fail(DESCRIPTOR + ' must be a JSON object')
    if descriptor.get('adapter') != 'r-scripts':
        fail(DESCRIPTOR + ' must declare "adapter": "r-scripts"; RigeOS Win Client runs only R-script packages')
    unknown = set(descriptor) - DESCRIPTOR_FIELDS
    missing = DESCRIPTOR_FIELDS - set(descriptor)
    if unknown or missing:
        fail('%s fields: unknown %s, missing %s (generate it with "pack", never by hand)'
             % (DESCRIPTOR, sorted(unknown), sorted(missing)))
    if descriptor['schema_version'] != 1 or type(descriptor['schema_version']) is not int:
        fail('schema_version must be 1')
    if descriptor['platform'] != 'windows-x64':
        fail('platform must be windows-x64')
    if descriptor['adapter_version'] != 1 or type(descriptor['adapter_version']) is not int:
        fail('adapter_version must be 1')
    check_miner_id(descriptor['id'])
    version = descriptor['version']
    if not isinstance(version, str) or not VERSION_PATTERN.fullmatch(version):
        fail('version %r is not a valid package version' % (version,))
    check_coins(descriptor['coins'])
    worker = descriptor['worker_max_length']
    if type(worker) is not int or not 1 <= worker <= 64:
        fail('worker_max_length must be an integer from 1 to 64')
    files = descriptor['files']
    if not isinstance(files, dict) or not 1 <= len(files) < MAX_ENTRIES:
        fail('files must list 1 to %d files' % (MAX_ENTRIES - 1))
    if any(name.casefold() == DESCRIPTOR for name in files):
        fail('files must not list %s itself' % DESCRIPTOR)
    seen = set()
    for name, digest in files.items():
        check_path(name)
        if name.casefold() in seen or not isinstance(digest, str) or not SHA256_PATTERN.fullmatch(digest):
            fail('files: %r is listed twice (ignoring case) or has an invalid SHA-256' % name)
        seen.add(name.casefold())
    executable = descriptor['executable']
    if executable not in files or not executable.lower().endswith('.exe'):
        fail('executable must be an .exe listed in files, got %r' % (executable,))
    runtime = check_runtime(descriptor['runtime'])
    for role in ROLES:
        if runtime['hooks'][role] not in files:
            fail('runtime.hooks.%s (%s) is not a file at the ZIP root' % (role, runtime['hooks'][role]))
    return descriptor


# ---------------------------------------------------------------------------------------------------------------
# verify
# ---------------------------------------------------------------------------------------------------------------

def is_link(info):
    return (info.external_attr >> 16) & 0o170000 == 0o120000


def read_package(path):
    """Read and validate a package ZIP. Returns (descriptor, {member: bytes digest})."""
    path = Path(path)
    if path.stat().st_size > MAX_ARCHIVE_BYTES:
        fail('%s is larger than %d bytes' % (path.name, MAX_ARCHIVE_BYTES))
    try:
        package = zipfile.ZipFile(path)
    except zipfile.BadZipFile:
        fail('%s is not a ZIP archive' % path.name)
    with package:
        entries = package.infolist()
        if len(entries) > MAX_ENTRIES or sum(e.file_size for e in entries) > MAX_EXPANDED_BYTES:
            fail('the ZIP has more than %d entries or expands beyond %d bytes' % (MAX_ENTRIES, MAX_EXPANDED_BYTES))
        digests, seen = {}, set()
        for entry in entries:
            name = entry.filename
            check_path(name.rstrip('/') if entry.is_dir() else name)
            if entry.is_dir():
                continue
            if is_link(entry) or name.casefold() in seen:
                fail('ZIP member %r is a symbolic link or a duplicate (ignoring case)' % name)
            if entry.file_size > MAX_FILE_BYTES:
                fail('ZIP member %r is larger than %d bytes' % (name, MAX_FILE_BYTES))
            seen.add(name.casefold())
            data = package.read(entry)
            check_binary(name, data)
            digests[name] = sha256(data)
        if DESCRIPTOR not in digests:
            fail('the ZIP root must contain %s (generated by "pack"); zip the package contents, not a folder'
                 % DESCRIPTOR)
        raw = package.read(DESCRIPTOR)
    if len(raw) > MAX_DESCRIPTOR_BYTES:
        fail(DESCRIPTOR + ' is larger than 1 MiB')
    try:
        descriptor = json.loads(raw.decode('utf-8'))
    except (UnicodeError, ValueError):
        fail(DESCRIPTOR + ' is not UTF-8 JSON')
    check_descriptor(descriptor)
    if raw != canonical(descriptor):
        fail(DESCRIPTOR + ' is not in canonical form; it was edited by hand (generate it with "pack")')
    return descriptor, digests


def junk(name):
    """Archive debris that never belongs in a package (macOS and Windows Explorer metadata)."""
    parts = PurePosixPath(name).parts
    return any(p == '__MACOSX' or p.startswith('._') or p in ('.DS_Store', 'Thumbs.db', 'desktop.ini')
               for p in parts)


def official_member(official, member):
    try:
        info = official.getinfo(member)
    except KeyError:
        programs = sorted(n for n in official.namelist() if n.lower().endswith('.exe') and not junk(n))
        fail('%s is not in the official ZIP; executables found: %s' % (member, programs or 'none'))
    if info.is_dir() or is_link(info) or not member.lower().endswith('.exe'):
        fail('%s must be the miner .exe inside the official ZIP' % member)
    return info


def compare_official(descriptor, official_path, official_exe):
    """Prove that every package file taken from the official ZIP is byte-identical to it."""
    files, executable = descriptor['files'], descriptor['executable']
    archive_bytes = Path(official_path).read_bytes()
    with zipfile.ZipFile(official_path) as official:
        info = official_member(official, official_exe)
        if sha256(official.read(info)) != files[executable]:
            fail('%s in the package is not byte-identical to %s in the official ZIP' % (executable, official_exe))
        root = PurePosixPath(official_exe).parent
        dest = PurePosixPath(executable).parent
        identical = [executable]
        for entry in official.infolist():
            if entry.is_dir() or entry.filename == official_exe or junk(entry.filename):
                continue
            try:
                relative = PurePosixPath(entry.filename).relative_to(root)
            except ValueError:
                continue
            target = str(dest / relative)
            if target in files:
                if sha256(official.read(entry)) != files[target]:
                    fail('%s in the package differs from %s in the official ZIP' % (target, entry.filename))
                identical.append(target)
    return {'archive': Path(official_path).name, 'sha256': sha256(archive_bytes), 'executable': official_exe,
            'identical_files': identical}


class _HTTPSOnlyRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if urllib.parse.urlsplit(newurl).scheme != 'https':
            fail('the download redirected to a non-HTTPS address')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def download(url):
    """Anonymous HTTPS download, exactly as a rig would fetch the install address."""
    opener = urllib.request.build_opener(_HTTPSOnlyRedirect())
    request = urllib.request.Request(url, headers={'User-Agent': 'rigeos-win-miner-sdk/' + SDK_VERSION})
    digest, size = hashlib.sha256(), 0
    try:
        with opener.open(request, timeout=300) as response:
            for chunk in iter(lambda: response.read(1024 * 1024), b''):
                size += len(chunk)
                if size > MAX_ARCHIVE_BYTES:
                    fail('the public download is larger than %d bytes' % MAX_ARCHIVE_BYTES)
                digest.update(chunk)
    except urllib.error.HTTPError as error:
        fail('anonymous download of %s returned HTTP %d' % (url, error.code))
    except (urllib.error.URLError, OSError) as error:
        fail('anonymous download of %s failed: %s' % (url, error))
    return digest.hexdigest(), size


def verify(path, official=None, official_exe=None, public_url=None, repo=None, report=print):
    path = Path(path)
    match = ARCHIVE_PATTERN.fullmatch(path.name)
    if not match:
        fail('file name %r must be <miner>-rigeos-win-<version>.zip' % path.name)
    descriptor, digests = read_package(path)
    miner, version = descriptor['id'], descriptor['version']
    if match.groups() != (miner, version):
        fail('file name %s does not match rigeos-miner.json (id %s, version %s); expected %s'
             % (path.name, miner, version, archive_name(miner, version)))
    base, revision = split_version(version)
    report('PASS  name        %s = miner %s, version %s (official %s%s)'
           % (path.name, miner, version, base, ', R-script revision %d' % revision if revision else ''))
    files = descriptor['files']
    members = set(digests) - {DESCRIPTOR}
    if members != set(files):
        fail('ZIP members and rigeos-miner.json files differ: not listed %s, missing %s'
             % (sorted(members - set(files)), sorted(set(files) - members)))
    for name, digest in files.items():
        if digests[name] != digest:
            fail('SHA-256 of %s does not match rigeos-miner.json (the ZIP was changed after pack)' % name)
    report('PASS  descriptor  %s: adapter r-scripts v1, platform windows-x64, coins %s, executable %s'
           % (DESCRIPTOR, ','.join(descriptor['coins']), descriptor['executable']))
    hooks = descriptor['runtime']['hooks']
    report('PASS  hooks       config=%s run=%s stats=%s' % (hooks['config'], hooks['run'], hooks['stats']))
    report('PASS  files       %d files, every SHA-256 matches, nothing unlisted' % len(files))
    result = {'gate': 'pass', 'zip': path.name, 'id': miner, 'version': version, 'official_version': base,
              'revision': revision, 'tag': 'v' + version, 'bytes': path.stat().st_size,
              'sha256': sha256(path.read_bytes()), 'executable': descriptor['executable'], 'hooks': hooks,
              'files': len(files)}
    if repo:
        release_repo(miner, repo)
        result['download_url'] = download_url(repo, miner, version)
    if official or official_exe:
        if not (official and official_exe):
            fail('--official and --official-exe go together')
        result['official'] = compare_official(descriptor, official, official_exe)
        report('PASS  official    %s byte-identical to %s (%s)'
               % (', '.join(result['official']['identical_files']), official_exe, result['official']['archive']))
    else:
        report('NOTE  official    not compared (pass --official and --official-exe before publishing)')
    if public_url:
        published_repo = check_public_url(public_url, miner, version)
        if repo and published_repo != repo:
            fail('public URL belongs to %s, not %s' % (published_repo, repo))
        digest, size = download(public_url)
        if (digest, size) != (result['sha256'], result['bytes']):
            fail('the public download (%d bytes, %s) is not this file (%d bytes, %s)'
                 % (size, digest, result['bytes'], result['sha256']))
        result['public_url'] = public_url
        report('PASS  public      %s (%d bytes, sha256 %s)' % (public_url, size, digest))
    return result


# ---------------------------------------------------------------------------------------------------------------
# pack
# ---------------------------------------------------------------------------------------------------------------

def script_files(directory, hooks):
    """Wrapper files from the R-scripts directory: {package path: bytes}."""
    directory = Path(directory)
    if not directory.is_dir():
        fail('R-scripts directory %s does not exist' % directory)
    found = {}
    for path in sorted(directory.rglob('*')):
        relative = path.relative_to(directory).as_posix()
        if any(part.startswith('.') or part == '__pycache__' for part in PurePosixPath(relative).parts):
            continue
        if path.is_symlink():
            fail('%s is a symbolic link; copy the file instead' % path)
        if not path.is_file() or junk(relative) or relative.endswith('.pyc'):
            continue
        check_path(relative)
        found[relative] = path.read_bytes()
    for role in ROLES:
        if hooks[role] not in found:
            fail('runtime.hooks.%s is %s, but %s has no such file at its top level (names are case-sensitive)'
                 % (role, hooks[role], directory))
    return found


def official_files(official, official_exe, includes, dest):
    """Files taken unmodified from the official ZIP: {package path: bytes}, the executable first."""
    info = official_member(official, official_exe)
    root = PurePosixPath(official_exe).parent
    dest = PurePosixPath(dest) if dest else PurePosixPath('')

    def place(member):
        try:
            return str(dest / PurePosixPath(member).relative_to(root))
        except ValueError:
            fail('%s is outside %s/, the folder of the miner executable; only that folder is wrapped'
                 % (member, root))

    executable = place(official_exe)
    found = {executable: official.read(info)}
    for pattern in includes:
        matched = [e for e in official.infolist()
                   if not e.is_dir() and not junk(e.filename) and fnmatch.fnmatchcase(e.filename, pattern)]
        if not matched:
            fail('--include %r matches no file in the official ZIP' % pattern)
        for entry in matched:
            if is_link(entry):
                fail('%s in the official ZIP is a symbolic link' % entry.filename)
            target = place(entry.filename)
            check_path(target)
            found.setdefault(target, official.read(entry))
    return executable, found


def write_member(archive, name, data, date_time):
    info = zipfile.ZipInfo(name, date_time)
    info.compress_type = zipfile.ZIP_DEFLATED
    info.create_system = 3
    info.external_attr = 0o600 << 16
    archive.writestr(info, data)


def pack(options, report=print):
    miner = check_miner_id(options.miner)
    base = official_version(options.version)
    if options.revision is not None and options.revision < 1:
        fail('--revision must be 1 or more (leave it out for the first package of an official release)')
    version = base + ('-r%d' % options.revision if options.revision else '')
    if not VERSION_PATTERN.fullmatch(version):
        fail('package version %r is too long' % version)
    repo = release_repo(miner, options.repo)
    coins = check_coins(list(options.coin))
    if not 1 <= options.worker_max_length <= 64:
        fail('--worker-max-length must be from 1 to 64')
    try:
        runtime = json.loads(Path(options.runtime).read_text(encoding='utf-8'))
    except (OSError, UnicodeError, ValueError) as error:
        fail('cannot read %s as JSON: %s' % (options.runtime, error))
    check_runtime(runtime)
    if options.dest:
        check_path(options.dest)

    official_digest = sha256(Path(options.official).read_bytes())
    if options.official_sha256:
        expected = options.official_sha256.lower()
        expected = expected[len('sha256:'):] if expected.startswith('sha256:') else expected
        if expected != official_digest:
            fail('%s has SHA-256 %s, not the published %s' % (options.official, official_digest, expected))
    try:
        official = zipfile.ZipFile(options.official)
    except zipfile.BadZipFile:
        fail('%s is not a ZIP archive' % options.official)
    with official:
        executable, miner_files = official_files(official, options.official_exe, options.include or [], options.dest)
    wrapper = script_files(options.scripts, runtime['hooks'])

    taken = {DESCRIPTOR.casefold(): DESCRIPTOR}
    for name in list(miner_files) + list(wrapper):
        if name.casefold() in taken:
            fail('%s would be written twice (an official file, an R-scripts file or %s use the same name, '
                 'ignoring case)' % (name, DESCRIPTOR))
        taken[name.casefold()] = name
    for name in taken.values():
        for parent in PurePosixPath(name).parents:
            if str(parent) != '.' and str(parent).casefold() in taken:
                fail('%s needs a folder named like the file %s' % (name, parent))
    if len(taken) > MAX_ENTRIES:
        fail('a package holds at most %d files including %s' % (MAX_ENTRIES, DESCRIPTOR))
    for name, data in list(miner_files.items()) + list(wrapper.items()):
        if len(data) > MAX_FILE_BYTES:
            fail('%s is larger than %d bytes' % (name, MAX_FILE_BYTES))
        check_binary(name, data)

    # Order: miner executable, other official files, the three hooks, other wrapper files.
    ordered = [(executable, miner_files[executable])]
    ordered += [(n, miner_files[n]) for n in sorted(miner_files, key=casefold_key) if n != executable]
    hook_names = [runtime['hooks'][role] for role in ROLES]
    ordered += [(n, wrapper[n]) for n in hook_names]
    ordered += [(n, wrapper[n]) for n in sorted(wrapper, key=casefold_key) if n not in hook_names]
    descriptor = {'schema_version': 1, 'id': miner, 'version': version, 'platform': 'windows-x64',
                  'adapter': 'r-scripts', 'adapter_version': 1, 'coins': coins, 'executable': executable,
                  'files': {name: sha256(data) for name, data in ordered}, 'runtime': runtime,
                  'worker_max_length': options.worker_max_length}
    check_descriptor(descriptor)

    output = Path(options.output)
    output.mkdir(parents=True, exist_ok=True)
    final = output / archive_name(miner, version)
    if final.resolve() == Path(options.official).resolve():
        fail('the output would overwrite the official ZIP')
    # Build and verify under the final file name in a private folder, then move it into place.
    with tempfile.TemporaryDirectory(prefix='.rigeos-pack-', dir=str(output)) as directory:
        staged = Path(directory) / final.name
        with zipfile.ZipFile(staged, 'w', zipfile.ZIP_DEFLATED) as archive:
            for name, data in ordered:
                write_member(archive, name, data, MEMBER_TIME)
            write_member(archive, DESCRIPTOR, canonical(descriptor), DESCRIPTOR_TIME)
        result = verify(staged, options.official, options.official_exe, repo=repo, report=report)
        os.replace(staged, final)
    result.update(zip=str(final))
    return result


# ---------------------------------------------------------------------------------------------------------------
# command line
# ---------------------------------------------------------------------------------------------------------------

def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--sdk-version', action='version', version='rigeos-win-miner-sdk ' + SDK_VERSION)
    commands = parser.add_subparsers(dest='command', required=True)

    p = commands.add_parser('pack', help='wrap an official miner release into <miner>-rigeos-win-<version>.zip')
    p.add_argument('--official', required=True, help='the official Windows ZIP from the miner\'s GitHub release')
    p.add_argument('--official-exe', required=True,
                   help='path of the miner .exe inside the official ZIP, e.g. pearlfortune/miner.exe')
    p.add_argument('--miner', required=True, help='package id: a-z, 0-9, "_" and "-", e.g. pfminer')
    p.add_argument('--version', required=True, help='official release version, e.g. 2.4.3 (a leading v is dropped)')
    p.add_argument('--revision', type=int, help='N for the N-th R-script fix of the same official version (-rN)')
    p.add_argument('--coin', action='append', required=True, help='coin symbol; repeat for each supported coin')
    p.add_argument('--scripts', required=True, help='folder with R-config, R-run, R-stats and their helpers')
    p.add_argument('--runtime', required=True, help='runtime.json (becomes "runtime" in rigeos-miner.json)')
    p.add_argument('--repo', required=True, help='release repository <owner>/<miner>-rigeos-win-release')
    p.add_argument('--include', action='append', metavar='PATTERN',
                   help='also carry official files matching this pattern (path inside the official ZIP, e.g. '
                        '"xmrig-6.27.0/*.sys"); repeatable; must be in the folder of --official-exe')
    p.add_argument('--dest', default='', help='package folder for the official files (default: the ZIP root)')
    p.add_argument('--worker-max-length', type=int, default=64, help='longest worker name the miner accepts')
    p.add_argument('--official-sha256', help='SHA-256 GitHub publishes for the official asset ("sha256:..." ok)')
    p.add_argument('--output', default='dist', help='output folder (default: dist)')

    v = commands.add_parser('verify', help='check a package like RigeOS Win Client, optionally against the '
                                           'official ZIP and the published GitHub asset')
    v.add_argument('zip', help='<miner>-rigeos-win-<version>.zip')
    v.add_argument('--official', help='the official ZIP the package was built from')
    v.add_argument('--official-exe', help='path of the miner .exe inside the official ZIP')
    v.add_argument('--public-url', help='published GitHub release asset URL to download and compare')
    v.add_argument('--repo', help='expected release repository <owner>/<miner>-rigeos-win-release')

    options = parser.parse_args(argv)
    try:
        if options.command == 'pack':
            result = pack(options)
        else:
            result = verify(options.zip, options.official, options.official_exe, options.public_url, options.repo)
    except (PackageError, OSError) as error:
        print('RIGEOS_%s FAIL: %s' % (options.command.upper(), error))
        return 1
    print(json.dumps(result, indent=2, sort_keys=True))
    print('RIGEOS_%s PASSED %s sha256=%s' % (options.command.upper(), result['zip'], result['sha256']))
    return 0


if __name__ == '__main__':
    sys.exit(main())
