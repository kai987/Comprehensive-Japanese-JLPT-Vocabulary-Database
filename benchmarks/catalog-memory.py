"""Measure serialization only, using every actual public entry and search shard.
Run baseline and streaming in separate processes; compare emitted bytes, not just counts.
"""
import argparse,hashlib,json,resource,subprocess,sys,tempfile,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from scripts.json_shards import JsonShards

def digest(path):
    with path.open('rb') as f: return hashlib.file_digest(f,'sha256').hexdigest()

def run(mode,catalog,out):
    m=json.loads((catalog/'manifest.json').read_text())
    start=time.perf_counter(); records=0; hashes={}; sources={}
    for kind,capacity in [('entries',1024),('search',256)]:
        dest=out/kind;dest.mkdir(parents=True)
        paths=sorted((catalog/m['version']/kind).glob('*.json'))
        if mode=='baseline':
            buckets={int(p.stem):json.loads(p.read_text(encoding='utf-8')) for p in paths}
            for bucket,rows in buckets.items():
                records+=len(rows)
                (dest/f'{bucket}.json').write_text(json.dumps(rows,ensure_ascii=False,separators=(',',':')),encoding='utf-8')
            del buckets,rows
        else:
            writer=JsonShards(dest,capacity)
            for path in paths:
                rows=json.loads(path.read_text(encoding='utf-8'));records+=len(rows)
                for row in rows:writer.add(int(path.stem),row)
                del rows
            writer.finish()
        for path in paths:
            key=kind+'/'+path.name;hashes[key]=digest(dest/path.name);sources[key]=digest(path)
    return dict(records=records,files=len(hashes),seconds=round(time.perf_counter()-start,3),
                peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
                hashes=hashes,source_byte_matches=sum(hashes[k]==sources[k] for k in hashes))

def main():
    p=argparse.ArgumentParser();p.add_argument('catalog',type=Path);p.add_argument('--output',type=Path)
    p.add_argument('--mode',choices=['baseline','stream']);p.add_argument('--dest',type=Path);a=p.parse_args()
    if a.mode:print(json.dumps(run(a.mode,a.catalog,a.dest)));return
    with tempfile.TemporaryDirectory() as tmp:
        results={}
        for mode in ['baseline','stream']:
            results[mode]=json.loads(subprocess.check_output([sys.executable,__file__,str(a.catalog),'--mode',mode,'--dest',str(Path(tmp)/mode)],text=True))
        if results['baseline'].pop('hashes')!=results['stream'].pop('hashes'):raise RuntimeError('JSON shard output differs')
        if results['baseline']['records']!=results['stream']['records']:raise RuntimeError('row count differs')
        report=dict(scope='actual public entry and search shard serialization; not end-to-end raw SQLite export',equal_bytes=True,**results)
        a.output.write_text(json.dumps(report,indent=2)+'\n')
        print(json.dumps(report,indent=2))
if __name__=='__main__':main()
