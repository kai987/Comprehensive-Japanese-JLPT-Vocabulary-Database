"""Validated, same-date official NG source pair; no stale or mixed-file reuse."""
import argparse,gzip,hashlib,json,re
from datetime import date
from pathlib import Path
from lxml import etree as ET

FILES=('JMdict_NG.gz','JMdict_e_NG_examp.gz')
INFO='source-pair.json'
MAX_AGE=31

def digest(path):
    h=hashlib.sha256()
    with path.open('rb') as f:
        for chunk in iter(lambda:f.read(1048576),b''):h.update(chunk)
    return h.hexdigest()

def inspect(path,today=None):
    with gzip.open(path,'rb') as f:
        _,root=next(iter(ET.iterparse(f,events=('start',),resolve_entities=False,load_dtd=False,no_network=True)))
        if root.tag!='JMdict' or root.get('version')!='1.10':raise ValueError(f'not NG 1.10: {path.name}')
        created=root.get('created','')
    age=((today or date.today())-date.fromisoformat(created)).days
    if not -1<=age<=MAX_AGE:raise ValueError('source snapshot expired or future-dated')
    # Read gzip through EOF to verify CRC and completeness.
    with gzip.open(path,'rb') as f:
        for _ in iter(lambda:f.read(1048576),b''):pass
    return {'created':created,'sha256':digest(path),'bytes':path.stat().st_size}

def inspect_pair(root,today=None):
    root=Path(root)
    if not root.is_dir() or root.is_symlink():raise ValueError('missing source pair')
    data={}
    for name in FILES:
        p=root/name
        if not p.is_file() or p.is_symlink():raise ValueError(f'missing source: {name}')
        data[name]=inspect(p,today)
    if len({v['created'] for v in data.values()})!=1:raise ValueError('NG snapshot dates differ')
    return {'schema':1,'files':data,'created':data[FILES[0]]['created'],'source':'EDRDG official HTTPS'}

def seal(root,today=None):
    root=Path(root);r=inspect_pair(root,today)
    if set(p.name for p in root.iterdir())!=set(FILES):raise ValueError('unexpected raw source file')
    (root/INFO).write_text(json.dumps(r,sort_keys=True)+'\n',encoding='utf-8')
    return r

def check(root,today=None):
    root=Path(root);r=inspect_pair(root,today)
    if set(p.name for p in root.iterdir())!=set(FILES)|{INFO}:raise ValueError('unexpected raw source file')
    info=root/INFO
    if not info.is_file() or info.is_symlink() or json.loads(info.read_text(encoding='utf-8'))!=r:raise ValueError('source pair checksum mismatch')
    return r

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('cmd',choices=('seal','check'));p.add_argument('directory',type=Path);a=p.parse_args()
    try:print(json.dumps((seal if a.cmd=='seal' else check)(a.directory)))
    except (ValueError,OSError,KeyError,TypeError,StopIteration,ET.XMLSyntaxError) as e:p.exit(1,f'Source pair rejected: {e}\n')

if __name__=='__main__':main()
