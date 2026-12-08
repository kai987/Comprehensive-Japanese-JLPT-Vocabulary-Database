"""Explicit, content-bound validation contexts for historical regression data.

These locks do not change production freshness. A frozen source pair binds both
complete gzip files and their original date; a frozen catalog additionally binds
the original producer, version and complete SHA-256 inventory.
"""
import hashlib
import json
import re
from datetime import date
from pathlib import Path

SOURCE_FILES=('JMdict_NG.gz','JMdict_e_NG_examp.gz')
HASH=re.compile(r'[0-9a-f]{64}')


def require(condition,message):
    if not condition:raise ValueError(message)


def digest(path):
    result=hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda:stream.read(1024*1024),b''):result.update(block)
    return result.hexdigest()


def validate_lock(lock,kind=None):
    require(isinstance(lock,dict) and type(lock.get('schema')) is int and lock['schema']==1,
            'invalid frozen validation schema')
    actual=lock.get('kind')
    require(actual in ('source-pair','catalog') and (kind is None or actual==kind),
            'wrong frozen validation kind')
    require(isinstance(lock.get('created'),str) and date.fromisoformat(lock['created']).isoformat()==lock['created'],
            'invalid frozen creation date')
    if actual=='source-pair':
        require(set(lock)=={'schema','kind','created','files'} and isinstance(lock['files'],dict) and
                set(lock['files'])==set(SOURCE_FILES),'invalid frozen source fields')
        for info in lock['files'].values():
            require(isinstance(info,dict) and set(info)=={'sha256','bytes'} and
                    isinstance(info['sha256'],str) and HASH.fullmatch(info['sha256']) is not None and
                    type(info['bytes']) is int and info['bytes']>0,'invalid frozen source digest/size')
    else:
        require(set(lock)=={'schema','kind','created','snapshot','version','producer','inventory_sha256'},
                'invalid frozen catalog fields')
        require(all(isinstance(lock[key],str) and HASH.fullmatch(lock[key]) is not None
                    for key in ('snapshot','producer','inventory_sha256')),'invalid frozen catalog digest')
        require(isinstance(lock['version'],str) and re.fullmatch(r'[0-9a-f]{20}',lock['version']) is not None,
                'invalid frozen catalog version')
    return lock


def load_lock(path,kind=None):
    path=Path(path)
    require(path.is_file() and not path.is_symlink() and path.stat().st_size<=65536,
            'invalid frozen validation lock file')
    return validate_lock(json.loads(path.read_text(encoding='utf-8')),kind)


def validate_source(lock,name,info):
    validate_lock(lock,'source-pair')
    require(name in lock['files'] and info['created']==lock['created'],
            'frozen source date/name mismatch')
    require({key:info[key] for key in ('sha256','bytes')}==lock['files'][name],
            'frozen source checksum/size mismatch')


def validate_manifest(lock,manifest):
    validate_lock(lock)
    snapshot=lock['files'][SOURCE_FILES[0]]['sha256'] if lock['kind']=='source-pair' else lock['snapshot']
    require(manifest.get('created')==lock['created'] and manifest.get('snapshot')==snapshot,
            'frozen catalog snapshot/date mismatch')
    if lock['kind']=='catalog':
        require(manifest.get('version')==lock['version'],'frozen catalog version mismatch')


def validate_inventory(lock,path,producer):
    validate_lock(lock)
    if lock['kind']=='catalog':
        require(producer==lock['producer'],'frozen catalog producer mismatch')
        require(digest(path)==lock['inventory_sha256'],'frozen catalog inventory checksum mismatch')
