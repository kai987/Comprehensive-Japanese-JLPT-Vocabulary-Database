"""Validated, same-date official NG source pair; no stale or mixed-file reuse."""
import argparse,gzip,hashlib,json,re
from datetime import date
from pathlib import Path
from lxml import etree as ET
try:
    from .frozen_validation import load_lock,validate_lock,validate_source
except ImportError:
    from frozen_validation import load_lock,validate_lock,validate_source

FILES=('JMdict_NG.gz','JMdict_e_NG_examp.gz')
INFO='source-pair.json'
MAX_AGE=31

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()

def inspect(path,today=None,*,frozen=None):
    with gzip.open(path,'rb') as f:
        _,root=next(iter(ET.iterparse(f,events=('start',),resolve_entities=False,load_dtd=False,no_network=True)))
        if root.tag!='JMdict' or root.get('version')!='1.10':raise ValueError(f'not NG 1.10: {path.name}')
        created=root.get('created','')
    if frozen is None:
        age=((today or date.today())-date.fromisoformat(created)).days
        if not -1<=age<=MAX_AGE:raise ValueError('source snapshot expired or future-dated')
    else:
        validate_lock(frozen,'source-pair')
        if created!=frozen['created']:raise ValueError('frozen source date mismatch')
    # Read gzip through EOF to verify CRC and completeness.
    with gzip.open(path,'rb') as f:
        for _ in iter(lambda:f.read(1048576),b''):pass
    info={'created':created,'sha256':digest(path),'bytes':path.stat().st_size}
    if frozen is not None:validate_source(frozen,path.name,info)
    return info

def inspect_pair(root,today=None,*,frozen=None):
    root=Path(root)
    if not root.is_dir() or root.is_symlink():raise ValueError('missing source pair')
    data={}
    for name in FILES:
        p=root/name
        if not p.is_file() or p.is_symlink():raise ValueError(f'missing source: {name}')
        data[name]=inspect(p,today,frozen=frozen)
    if len({v['created'] for v in data.values()})!=1:raise ValueError('NG snapshot dates differ')
    return {'schema':1,'files':data,'created':data[FILES[0]]['created'],'source':'EDRDG official HTTPS'}

def seal(root,today=None,*,frozen=None):
    root=Path(root);r=inspect_pair(root,today,frozen=frozen)
    if set(p.name for p in root.iterdir())!=set(FILES):raise ValueError('unexpected raw source file')
    (root/INFO).write_text(json.dumps(r,sort_keys=True)+'\n',encoding='utf-8')
    return r

def check(root,today=None,*,frozen=None):
    root=Path(root);r=inspect_pair(root,today,frozen=frozen)
    if set(p.name for p in root.iterdir())!=set(FILES)|{INFO}:raise ValueError('unexpected raw source file')
    info=root/INFO
    if not info.is_file() or info.is_symlink() or json.loads(info.read_text(encoding='utf-8'))!=r:raise ValueError('source pair checksum mismatch')
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('cmd',choices=('seal','check'));p.add_argument('directory',type=Path)
    p.add_argument('--frozen-lock',type=Path,help='explicit SHA/date lock for historical regression sources');a=p.parse_args()
    try:print(json.dumps((seal if a.cmd=='seal' else check)(a.directory,frozen=load_lock(a.frozen_lock,'source-pair') if a.frozen_lock else None)))
    except (ValueError,OSError,KeyError,TypeError,StopIteration,ET.XMLSyntaxError) as e:p.exit(1,f'Source pair rejected: {e}\n')

if __name__=='__main__':main()
