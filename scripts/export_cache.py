"""Verified, version-independent JSON core cache for production exports.

The cache contains only stable public entries and indices. Every restore copies
into private staging, verifies complete byte identities, and is followed by the
normal full public seal. No hard link or mutable cache file is published.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

from .catalog_identity import producer_inputs
from .kana_index import GROUPS,shard_name
from .pos_index import POS_KEYS
from .browse_index import allowed_file as browse_file,SCHEMA as BROWSE_SCHEMA,BLOCK_SIZE as BROWSE_BLOCK_SIZE
from .layer_cache import LAYERS,identities as database_identities,fingerprint

MANIFEST='core-cache.json'
CORE_DIRS=frozenset(('entries','search','levels','kana','pos','browse'))
MAX_BYTES=750*1024*1024
MAX_FILE_BYTES=32*1024*1024
MAX_FILES=32768
MAX_MANIFEST_BYTES=8*1024*1024
HASH=re.compile(r'[0-9a-f]{64}')
# New modules and data files are included by default. Only these independently
# regenerated dynamic inputs are excluded, never an import tree rooted at the
# orchestration module (which also imports all candidate policies).
DYNAMIC_INPUTS=frozenset(('scripts/catalog_export.py','scripts/chinese_sense_match.py',
    'scripts/chinese_gloss_variants.py','scripts/chinese_references.py',
    'scripts/chinese_supplements.py','scripts/chinese-supplements.json',
    'scripts/chinese_buckets.py'))
SUMMARY_FIELDS=frozenset(('entries','levelCount','chineseCount','exampleCount','kanaCounts','posCounts'))


def require(ok,message):
    if not ok:raise ValueError(message)


def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')


def identity(source,tomoshi,*,repo=None):
    layers=database_identities(source,tomoshi)
    return {'schema':1,'kind':'stable-public-core',
            'layers':{name:fingerprint(layers[name]) for name in LAYERS},
            'code':{name:value for name,value in producer_inputs(repo).items() if name not in DYNAMIC_INPUTS}}


def validate_summary(summary,expected_entries=None):
    require(isinstance(summary,dict) and SUMMARY_FIELDS<=summary.keys() and
            summary.keys()<=SUMMARY_FIELDS|{'browseIndex','browseBlockSize'},'invalid core summary fields')
    total=summary['entries']
    require(type(total) is int and total>0,'invalid core entry count')
    if expected_entries is not None:require(total==expected_entries,'core entry count mismatch')
    require(all(type(summary[k]) is int and 0<=summary[k]<=total
                for k in ('levelCount','chineseCount','exampleCount')),'invalid core feature counts')
    for name,keys in (('kanaCounts',GROUPS),('posCounts',POS_KEYS)):
        counts=summary[name]
        require(isinstance(counts,dict) and set(counts)==set(keys) and
                all(type(n) is int and 0<=n<=total for n in counts.values()),'invalid core index counts')
    require(sum(summary['kanaCounts'].values())>=total and summary['posCounts']['all']==total,
            'incomplete core index coverage')
    if 'browseIndex' in summary or 'browseBlockSize' in summary:
        require(type(summary.get('browseIndex')) is int and summary['browseIndex']==BROWSE_SCHEMA and
                type(summary.get('browseBlockSize')) is int and summary['browseBlockSize']==BROWSE_BLOCK_SIZE,
                'invalid core browse capabilities')


def allowed_path(relative,entry_count):
    parts=Path(relative).parts
    if len(parts)!=2 or parts[0] not in CORE_DIRS or '\\' in relative:return False
    directory,name=parts
    if directory in ('entries','search'):
        return re.fullmatch(r'(0|[1-9][0-9]*)\.json',name) is not None and int(name[:-5])<(1024 if directory=='entries' else 256)
    if directory=='levels':return name in {f'N{i}.json' for i in range(1,6)}
    if directory=='kana':return name in {shard_name(group) for group in GROUPS}
    if directory=='pos':return name in {group+'.json' for group in POS_KEYS}
    return browse_file(name,entry_count)


def paths(root,entry_count,*,cache=False):
    """Validate paths and byte budgets before opening any cached content."""
    require(root.is_dir() and not root.is_symlink(),'invalid core directory')
    found={};total=0
    for path in sorted(root.rglob('*')):
        relative=path.relative_to(root).as_posix()
        require(not path.is_symlink(),'core symlink is not allowed')
        if path.is_dir():
            require(relative in CORE_DIRS,'unexpected core directory');continue
        require(path.is_file(),'core path is not a regular file')
        if cache and relative==MANIFEST:continue
        require(allowed_path(relative,entry_count),'unexpected core file: '+relative)
        size=path.stat().st_size
        require(size<=MAX_FILE_BYTES,'core file size limit')
        total+=size;found[relative]=path
        require(len(found)<=MAX_FILES and total<=MAX_BYTES,'core size budget')
    required={f'levels/N{i}.json' for i in range(1,6)}
    required|={'kana/'+shard_name(g) for g in GROUPS}|{'pos/'+g+'.json' for g in POS_KEYS}
    require(required<=found.keys() and any(p.startswith('entries/') for p in found) and
            any(p.startswith('search/') for p in found),'missing required core files')
    return found


def copy_verified(source,destination,expected=None):
    """Copy and hash the exact bytes being published, never link the cache."""
    destination.parent.mkdir(parents=True,exist_ok=True)
    digest=hashlib.sha256();size=0
    with source.open('rb') as src,destination.open('xb') as dst:
        for block in iter(lambda:src.read(1024*1024),b''):
            size+=len(block);require(size<=MAX_FILE_BYTES,'core file grew beyond limit')
            digest.update(block);dst.write(block)
    proof={'bytes':size,'sha256':digest.hexdigest()}
    if expected is not None:require(proof==expected,'core checksum mismatch')
    return proof


class ExportCache:
    def __init__(self,root,expected_identity):
        require(isinstance(expected_identity,dict) and set(expected_identity)=={'schema','kind','layers','code'} and
                type(expected_identity['schema']) is int and expected_identity['schema']==1 and
                expected_identity['kind']=='stable-public-core' and isinstance(expected_identity['layers'],dict) and
                set(expected_identity['layers'])==set(LAYERS) and isinstance(expected_identity['code'],dict) and
                all(isinstance(value,str) and HASH.fullmatch(value) is not None
                    for value in (*expected_identity['layers'].values(),*expected_identity['code'].values())),
                'invalid core identity')
        self.root=Path(root);self.identity=expected_identity;self.key=fingerprint(expected_identity)
        require(not self.root.is_symlink(),'core cache root cannot be a symlink')

    @property
    def path(self):return self.root/self.key

    def load_into(self,destination,expected_entries=None):
        destination=Path(destination)
        require(not destination.is_symlink() and (not destination.exists() or
                (destination.is_dir() and not any(destination.iterdir()))),'core restore destination is not empty')
        if not self.path.exists() and not self.path.is_symlink():return None
        try:
            require(self.path.is_dir() and not self.path.is_symlink(),'invalid core cache directory')
            manifest=self.path/MANIFEST
            require(manifest.is_file() and not manifest.is_symlink() and manifest.stat().st_size<=MAX_MANIFEST_BYTES,
                    'invalid core manifest')
            info=json.loads(manifest.read_text(encoding='utf-8'))
            require(isinstance(info,dict) and set(info)=={'schema','key','identity','summary','summary_sha256','files'} and
                    type(info['schema']) is int and info['schema']==1 and info['key']==self.key and
                    encode(info['identity'])==encode(self.identity),'core identity mismatch')
            validate_summary(info['summary'],expected_entries)
            require(fingerprint(info['summary'])==info['summary_sha256'],'core summary checksum mismatch')
            original=paths(self.path,info['summary']['entries'],cache=True)
            require(isinstance(info['files'],dict) and original.keys()==info['files'].keys(),'core file set mismatch')
            for value in info['files'].values():
                require(isinstance(value,dict) and set(value)=={'bytes','sha256'} and
                        type(value['bytes']) is int and 0<=value['bytes']<=MAX_FILE_BYTES and
                        isinstance(value['sha256'],str) and HASH.fullmatch(value['sha256']) is not None,
                        'invalid core file proof')
            require(sum(value['bytes'] for value in info['files'].values())<=MAX_BYTES,'core size budget')
            require(bool(any(name.startswith('browse/') for name in original))==('browseIndex' in info['summary']),
                    'core browse capability mismatch')
            destination.parent.mkdir(parents=True,exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='core-restore-',dir=destination.parent) as temporary:
                staged=Path(temporary)/'core';staged.mkdir()
                for relative,path in original.items():copy_verified(path,staged/relative,info['files'][relative])
                if destination.exists():destination.rmdir()
                staged.rename(destination)
            # The cache metadata is canonically sorted; public manifest bytes
            # retain the original producer's explicit index-key order.
            return {**info['summary'],
                    'kanaCounts':{key:info['summary']['kanaCounts'][key] for key in GROUPS},
                    'posCounts':{key:info['summary']['posCounts'][key] for key in POS_KEYS}}
        except (OSError,ValueError,KeyError,TypeError) as error:
            print('Export cache rejected: '+str(error),file=sys.stderr,flush=True)
            return None

    def store_from(self,source,summary):
        source=Path(source);validate_summary(summary)
        original=paths(source,summary['entries'])
        self._store_files(original,summary)

    def store_sealed(self,root,producer,*,frozen=None):
        """Persist only after the final full public seal has succeeded."""
        from . import public_catalog
        root=Path(root)
        public_catalog.check(root,producer,frozen=frozen)
        manifest=public_catalog.read_json(root/'manifest.json');version=manifest['version']
        summary={name:manifest[name] for name in SUMMARY_FIELDS}
        for name in ('browseIndex','browseBlockSize'):
            if name in manifest:summary[name]=manifest[name]
        validate_summary(summary)
        inventory=public_catalog.read_json(root/public_catalog.INVENTORY)['files']
        original={name.removeprefix(version+'/'):root/name for name in inventory
                  if name.startswith(version+'/') and allowed_path(name.removeprefix(version+'/'),summary['entries'])}
        proof={name.removeprefix(version+'/'):value for name,value in inventory.items()
               if name.startswith(version+'/') and allowed_path(name.removeprefix(version+'/'),summary['entries'])}
        self._store_files(original,summary,proof)

    def _store_files(self,original,summary,expected=None):
        require(len(original)<=MAX_FILES,'core file count limit')
        require(bool(any(name.startswith('browse/') for name in original))==('browseIndex' in summary),
                'core browse capability mismatch')
        self.root.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(prefix='core-store-',dir=self.root) as temporary:
            staged=Path(temporary)/'core';staged.mkdir();files={}
            for relative,path in original.items():
                files[relative]=copy_verified(path,staged/relative,expected[relative] if expected is not None else None)
            require(sum(proof['bytes'] for proof in files.values())<=MAX_BYTES,'core size budget')
            info={'schema':1,'key':self.key,'identity':self.identity,'summary':summary,
                  'summary_sha256':fingerprint(summary),'files':files}
            encoded=encode(info)
            require(len(encoded)<=MAX_MANIFEST_BYTES,'core manifest size limit')
            (staged/MANIFEST).write_bytes(encoded+b'\n')
            if self.path.is_symlink():self.path.unlink()
            elif self.path.exists():
                if self.path.is_dir():shutil.rmtree(self.path)
                else:self.path.unlink()
            staged.rename(self.path)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source',type=Path);parser.add_argument('tomoshi',type=Path)
    parser.add_argument('--github-output',type=Path);args=parser.parse_args()
    key=fingerprint(identity(args.source,args.tomoshi))
    if args.github_output:
        with args.github_output.open('a',encoding='utf-8') as stream:stream.write('core='+key+'\n')
    print(json.dumps({'core':key}))


if __name__=='__main__':main()
