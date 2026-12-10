"""Verified run-local copies of one sealed production JSON core cache.

``root`` is an export-cache parent containing exactly one content-addressed
key directory. A description binds all regular files, including the actual
``core-cache.json`` bytes, to an execution and its pending DB seed result. This
binding does not approve that result or grant publication eligibility. Consumers
must separately verify their accepted reference and the description file's
externally supplied SHA; ``validate_description`` needs no large cache download.

Copies are staged privately, rehashed, checked for independent inodes, and only
then published at a new destination. This module never edits the source cache
or changes production cache restoration/recovery behavior.
"""

import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import tempfile

from scripts.browse_index import BLOCK_SIZE, COUNT_FILES, SCHEMA as BROWSE_SCHEMA, allowed_file
from scripts.kana_index import GROUPS, shard_name
from scripts.pos_index import POS_KEYS


MANIFEST = 'core-cache.json'
LAYERS = {'master', 'examples', 'chinese'}
CORE_DIRS = {'entries', 'search', 'levels', 'kana', 'pos', 'browse'}
MAX_BYTES = 750 * 1024 * 1024
MAX_FILE_BYTES = 32 * 1024 * 1024
MAX_FILES = 32768
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
SUMMARY_FIELDS = {'entries', 'levelCount', 'chineseCount', 'exampleCount',
                  'kanaCounts', 'posCounts'}
HASH = re.compile(r'[0-9a-f]{64}\Z')
EXECUTION = re.compile(r'[A-Za-z0-9_.:-]{1,200}\Z')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def _encoded(value):
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True,
                          separators=(',', ':'), allow_nan=False).encode('utf-8')
    except (TypeError, ValueError, UnicodeError, RecursionError) as error:
        raise ValueError('snapshot metadata is not finite canonical JSON') from error


def _digest(value):
    return hashlib.sha256(_encoded(value)).hexdigest()


def _hash(value):
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def _relative(value):
    return (isinstance(value, str) and 0 < len(value) <= 4096 and value != '.'
            and not any(ord(char) < 32 or ord(char) == 127 for char in value)
            and '\\' not in value and not PurePosixPath(value).is_absolute()
            and '..' not in PurePosixPath(value).parts
            and PurePosixPath(value).as_posix() == value)


def _directory(path, label):
    try:
        mode = path.lstat().st_mode
    except OSError as error:
        raise ValueError('missing snapshot directory: ' + label) from error
    require(stat.S_ISDIR(mode), 'snapshot directory is not a regular directory: ' + label)


def _state(info):
    return (info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns, info.st_ctime_ns)


def _file(path, limit, *, read=False):
    """Bounded regular-file reads; FIFOs and leaf symlinks cannot block/open."""
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= limit,
            'invalid or oversized snapshot file: ' + str(path))
    flags = os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_NONBLOCK', 0)
    digest, length, chunks = hashlib.sha256(), 0, []
    with os.fdopen(os.open(path, flags), 'rb') as stream:
        opened = os.fstat(stream.fileno())
        require(stat.S_ISREG(opened.st_mode) and _state(opened) == _state(before),
                'snapshot file changed before reading')
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            length += len(chunk)
            require(length <= limit, 'snapshot file grew beyond its budget')
            digest.update(chunk)
            if read:
                chunks.append(chunk)
        require(_state(os.fstat(stream.fileno())) == _state(before),
                'snapshot file changed while reading')
    after = path.lstat()
    require(stat.S_ISREG(after.st_mode) and _state(after) == _state(before)
            and length == before.st_size, 'snapshot file changed after reading')
    proof = {'bytes': length, 'sha256': digest.hexdigest()}
    return (proof, b''.join(chunks)) if read else proof


def _json(raw):
    def unique(pairs):
        value = {}
        for key, child in pairs:
            require(key not in value, 'duplicate snapshot manifest JSON key')
            value[key] = child
        return value

    def invalid_number(_value):
        raise ValueError('snapshot manifest requires finite integer numbers')

    try:
        return json.loads(raw, object_pairs_hook=unique,
                          parse_float=invalid_number, parse_constant=invalid_number)
    except (UnicodeError, json.JSONDecodeError, RecursionError) as error:
        raise ValueError('invalid snapshot manifest JSON') from error


def _proof(proof, limit):
    require(isinstance(proof, dict) and set(proof) == {'bytes', 'sha256'}
            and type(proof['bytes']) is int and 0 <= proof['bytes'] <= limit
            and _hash(proof['sha256']), 'invalid snapshot file bytes/SHA-256 proof')


def _payload_path(name, entries):
    require(_relative(name), 'invalid snapshot relative path')
    parts = PurePosixPath(name).parts
    require(len(parts) == 2 and parts[0] in CORE_DIRS, 'unexpected snapshot payload path')
    directory, filename = parts
    if directory in ('entries', 'search'):
        require(re.fullmatch(r'(0|[1-9][0-9]*)\.json', filename) is not None
                and int(filename[:-5]) < (1024 if directory == 'entries' else 256),
                'invalid snapshot entry/search shard')
    elif directory == 'levels':
        require(filename in {f'N{i}.json' for i in range(1, 6)}, 'invalid snapshot level file')
    elif directory == 'kana':
        require(filename in {shard_name(group) for group in GROUPS}, 'invalid snapshot kana file')
    elif directory == 'pos':
        require(filename in {group + '.json' for group in POS_KEYS}, 'invalid snapshot POS file')
    else:
        require(allowed_file(filename, entries), 'invalid snapshot browse file')


def _core(core, key):
    require(_hash(key), 'invalid JSON cache key')
    require(isinstance(core, dict)
            and set(core) == {'schema', 'key', 'identity', 'summary', 'summary_sha256', 'files'}
            and type(core['schema']) is int and core['schema'] == 1
            and core['key'] == key, 'invalid snapshot core manifest schema/key')
    identity = core['identity']
    require(isinstance(identity, dict) and set(identity) == {'schema', 'kind', 'layers', 'code'}
            and type(identity['schema']) is int and identity['schema'] == 1
            and identity['kind'] == 'stable-public-core'
            and isinstance(identity['layers'], dict) and set(identity['layers']) == LAYERS
            and all(_hash(value) for value in identity['layers'].values())
            and isinstance(identity['code'], dict) and bool(identity['code'])
            and all(_relative(name) and _hash(value) for name, value in identity['code'].items()),
            'invalid snapshot producer/layer identity')
    require(_digest(identity) == key, 'snapshot cache key does not bind its identity')
    summary = core['summary']
    require(isinstance(summary, dict) and SUMMARY_FIELDS <= set(summary)
            and set(summary) <= SUMMARY_FIELDS | {'browseIndex', 'browseBlockSize'},
            'invalid snapshot core summary fields')
    entries = summary['entries']
    require(type(entries) is int and entries > 0, 'invalid snapshot entry count')
    require(all(type(summary[name]) is int and 0 <= summary[name] <= entries
                for name in ('levelCount', 'chineseCount', 'exampleCount')),
            'invalid snapshot feature counts')
    for name, keys in (('kanaCounts', set(GROUPS)), ('posCounts', set(POS_KEYS))):
        counts = summary[name]
        require(isinstance(counts, dict) and set(counts) == keys
                and all(type(count) is int and 0 <= count <= entries for count in counts.values()),
                'invalid snapshot index counts')
    require(sum(summary['kanaCounts'].values()) >= entries and summary['posCounts']['all'] == entries,
            'incomplete snapshot index counts')
    has_browse = 'browseIndex' in summary or 'browseBlockSize' in summary
    if has_browse:
        require(type(summary.get('browseIndex')) is int and summary['browseIndex'] == BROWSE_SCHEMA
                and type(summary.get('browseBlockSize')) is int and summary['browseBlockSize'] == BLOCK_SIZE,
                'invalid snapshot browse capability')
    require(_hash(core['summary_sha256']) and core['summary_sha256'] == _digest(summary),
            'snapshot summary digest mismatch')
    files = core['files']
    require(isinstance(files, dict) and 0 < len(files) <= MAX_FILES, 'snapshot file count budget')
    total = 0
    for name, proof in files.items():
        _payload_path(name, entries)
        _proof(proof, MAX_FILE_BYTES)
        total += proof['bytes']
        require(total <= MAX_BYTES, 'snapshot total payload bytes budget')
    required = {f'levels/N{i}.json' for i in range(1, 6)}
    required.update('kana/' + shard_name(group) for group in GROUPS)
    required.update('pos/' + group + '.json' for group in POS_KEYS)
    if has_browse:
        required.update('browse/' + name for name in COUNT_FILES)
    require(required <= set(files) and any(name.startswith('entries/') for name in files)
            and any(name.startswith('search/') for name in files), 'incomplete snapshot payload file set')
    require(any(name.startswith('browse/') for name in files) == has_browse,
            'snapshot browse capability/file mismatch')
    encoded = _encoded(core) + b'\n'
    require(0 < len(encoded) <= MAX_MANIFEST_BYTES, 'snapshot manifest bytes budget')
    return encoded


def _scan(root, key):
    root = Path(root)
    require(_hash(key), 'invalid JSON cache key')
    _directory(root, 'root')
    require({path.name for path in root.iterdir()} == {key}, 'snapshot must contain exactly one JSON cache key')
    folder = root / key
    _directory(folder, key)
    manifest_proof, raw = _file(folder / MANIFEST, MAX_MANIFEST_BYTES, read=True)
    core = _json(raw)
    require(raw == _core(core, key), 'snapshot manifest is not the canonical production format')
    expected_directories = {PurePosixPath(name).parts[0] for name in core['files']}
    require({path.name for path in folder.iterdir()} == expected_directories | {MANIFEST},
            'unexpected or missing snapshot key members')
    proofs = {key + '/' + MANIFEST: manifest_proof}
    for directory in sorted(expected_directories):
        parent = folder / directory
        _directory(parent, directory)
        expected_names = {PurePosixPath(name).name for name in core['files'] if name.startswith(directory + '/')}
        require({path.name for path in parent.iterdir()} == expected_names,
                'unexpected or missing snapshot payload files: ' + directory)
        for filename in sorted(expected_names):
            relative = directory + '/' + filename
            proof = _file(parent / filename, MAX_FILE_BYTES)
            require(proof == core['files'][relative], 'snapshot payload checksum mismatch: ' + relative)
            proofs[key + '/' + relative] = proof
    return core, proofs


def inventory(root, key):
    """Rehash the actual complete cache, rejecting all unlisted paths/types."""
    return _scan(root, key)[1]


def validate_description(description, *, execution_id, db_seed_sha256):
    """Validate small metadata after the caller checks its external raw SHA."""
    require(isinstance(execution_id, str) and EXECUTION.fullmatch(execution_id)
            and _hash(db_seed_sha256), 'invalid requested snapshot execution/DB seed identity')
    require(isinstance(description, dict)
            and set(description) == {'schema', 'kind', 'execution_id', 'parent', 'key', 'core', 'files'}
            and type(description['schema']) is int and description['schema'] == 2
            and description['kind'] == 'json-core-snapshot', 'invalid JSON snapshot description schema')
    parent = description['parent']
    require(isinstance(parent, dict) and set(parent) == {'kind', 'sha256'}
            and type(parent['kind']) is str and parent['kind'] == 'db-seed-pending'
            and _hash(parent['sha256']), 'invalid JSON snapshot pending DB parent')
    require(description['execution_id'] == execution_id
            and parent['sha256'] == db_seed_sha256,
            'JSON snapshot belongs to another execution or pending DB seed')
    key, core = description['key'], description['core']
    encoded = _core(core, key)
    expected = {key + '/' + name: proof for name, proof in core['files'].items()}
    expected[key + '/' + MANIFEST] = {'bytes': len(encoded), 'sha256': hashlib.sha256(encoded).hexdigest()}
    require(isinstance(description['files'], dict)
            and _encoded(description['files']) == _encoded(expected),
            'snapshot inventory does not bind the complete core manifest and payload')


def describe(root, key, *, execution_id, db_seed_sha256):
    """Describe actual sealed bytes; the caller writes and SHA-binds this JSON."""
    core, files = _scan(root, key)
    description = {'schema': 2, 'kind': 'json-core-snapshot', 'execution_id': execution_id,
                   'parent': {'kind': 'db-seed-pending', 'sha256': db_seed_sha256},
                   'key': key, 'core': core, 'files': files}
    validate_description(description, execution_id=execution_id, db_seed_sha256=db_seed_sha256)
    return description


def clone(source, destination, description, *, execution_id, db_seed_sha256):
    """Copy to a fresh independent tree; an invalid copy is never published."""
    validate_description(description, execution_id=execution_id, db_seed_sha256=db_seed_sha256)
    source, destination = Path(source), Path(destination)
    require(not destination.exists() and not destination.is_symlink(), 'snapshot destination already exists')
    require(not destination.resolve().is_relative_to(source.resolve())
            and not source.resolve().is_relative_to(destination.resolve()), 'snapshot copy directories overlap')
    require(not any(parent.is_symlink() for parent in destination.parents), 'snapshot destination parent is a symlink')
    key, expected = description['key'], description['files']
    require(inventory(source, key) == expected, 'snapshot source differs from its bound description')
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='json-snapshot-copy-', dir=destination.parent) as temporary:
        staged = Path(temporary) / 'checked'
        # Preserve any raced-in link as a link so post-copy validation rejects
        # it, rather than traversing a linked directory or publishing a link.
        shutil.copytree(source, staged, symlinks=True, copy_function=shutil.copy2)
        require(inventory(staged, key) == expected, 'copied snapshot differs from its bound description')
        for name in expected:
            original, copied = (source / name).lstat(), (staged / name).lstat()
            require(stat.S_ISREG(original.st_mode) and stat.S_ISREG(copied.st_mode)
                    and not os.path.samestat(original, copied) and copied.st_nlink == 1,
                    'snapshot copy must have independent regular-file inodes')
        # Snapshots may be read-only. Change modes only after proving these
        # copies cannot alias their source, so fault injection remains writable
        # without changing the sealed input or retaining executable mode bits.
        directories = {staged, staged / key}
        directories.update((staged / name).parent for name in expected)
        for directory in directories:
            directory.chmod(0o700)
        for name in expected:
            (staged / name).chmod(0o600)
        require(not destination.exists() and not destination.is_symlink(), 'snapshot destination appeared during copy')
        staged.rename(destination)
