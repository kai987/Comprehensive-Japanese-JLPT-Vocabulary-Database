"""Complete source and runtime identity for versioned public output.

Every regular source/data file below scripts is included automatically, including
future nested exporters or index modules. Only generated Python bytecode is
excluded. Build manifests and dependencies are covered without hashing user data.
"""
import hashlib
import json
import sqlite3
import sys
import unicodedata
from contextlib import closing
from pathlib import Path
from lxml import etree as ET

ROOT=Path(__file__).resolve().parents[1]


def file_digest(path):
    value=hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda:stream.read(1024*1024),b''):value.update(chunk)
    return value.hexdigest()


def producer_inputs(root=None):
    root=Path(root) if root is not None else ROOT
    directory=root/'scripts'
    if not directory.is_dir() or directory.is_symlink():raise ValueError('invalid producer scripts directory')
    files=[root/'requirements.txt']
    for path in directory.rglob('*'):
        if '__pycache__' in path.relative_to(directory).parts or path.suffix in ('.pyc','.pyo'):continue
        if path.is_symlink():raise ValueError('producer inputs cannot be symlinks')
        if path.is_file():files.append(path)
        elif not path.is_dir():raise ValueError('producer input is not a regular file')
    for pattern in ('requirements*.txt','requirements*.lock','pyproject.toml','uv.lock','poetry.lock'):
        files.extend(root.glob(pattern))
    result={}
    for path in sorted(set(files)):
        if not path.is_file() or path.is_symlink():raise ValueError('invalid producer dependency file')
        result[path.relative_to(root).as_posix()]=file_digest(path)
    return result


def producer_fingerprint(root=None):
    with closing(sqlite3.connect(':memory:')) as db:engine=db.execute('SELECT sqlite_source_id()').fetchone()[0]
    payload={'schema':1,'files':producer_inputs(root),'runtime':{
        'python':sys.version,'unicode':unicodedata.unidata_version,'sqlite':engine,
        'lxml':list(ET.LXML_VERSION),'libxml':list(ET.LIBXML_VERSION)}}
    return hashlib.sha256(json.dumps(payload,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()
