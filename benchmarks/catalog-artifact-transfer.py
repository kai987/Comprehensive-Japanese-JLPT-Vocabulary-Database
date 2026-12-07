"""Measure real Actions upload/download, not just local compression speed.
Each trial uses the same sealed public catalog and validates every returned byte.
"""
import argparse, hashlib, json, statistics, sys, time
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from scripts import public_catalog as pc

def load(path):return json.loads(path.read_text())
def save(path,data):path.write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n')
def mark(path,key):
    data=load(path) if path.exists() else {}
    data[key]=time.monotonic_ns()
    save(path,data)
def finish(path,mode,artifact,restored,reference,producer):
    d=load(path);meta=load(artifact)
    t=time.monotonic_ns()
    result=pc.check(restored,producer,workers=2)
    if (restored/pc.INVENTORY).read_bytes()!=(reference/pc.INVENTORY).read_bytes():
        raise ValueError('sealed inventory changed')
    if result['files']!=1351 or result['bytes']!=351643141 or result['version']!='834854b66761feeff3bc':
        raise ValueError('unexpected source catalog')
    d['check_end']=time.monotonic_ns()
    def secs(a,b):return round((d[b]-d[a])/1e9,3)
    phases={k:secs(a,b) for k,a,b in [
      ('pack','pack_start','pack_end'),('upload','upload_start','upload_end'),
      ('metadata','upload_end','download_start'),('download','download_start','download_end'),
      ('unpack','unpack_start','unpack_end'),('verify','unpack_end','check_end')]}
    report={'mode':mode,'artifact_id':meta['id'],'artifact_bytes':meta['size_in_bytes'],
            'phases_seconds':phases,'transport_seconds':round(sum(phases[k] for k in ('pack','upload','download','unpack')),3),
            'including_metadata_seconds':round(sum(phases[k] for k in ('pack','upload','metadata','download','unpack')),3),
            'equivalent':True,'catalog':result}
    save(path,report);print('TRIAL',json.dumps(report,ensure_ascii=False),flush=True)
def summary(directory,output):
    trials=[load(p) for p in sorted(directory.glob('trial-*.json'))]
    modes=('zip0','zip1','zip3','zip6','zstd3')
    if len(trials)!=10 or any(x.get('equivalent') is not True for x in trials):raise ValueError('incomplete verified trials')
    grouped={k:[x for x in trials if x['mode']==k] for k in modes}
    if any(len(v)!=2 for v in grouped.values()):raise ValueError('missing repetition')
    medians={}
    for mode,rows in grouped.items():
        medians[mode]={'transport_seconds':round(statistics.median(x['transport_seconds'] for x in rows),3),
                        'including_metadata_seconds':round(statistics.median(x['including_metadata_seconds'] for x in rows),3),
                        'artifact_bytes':round(statistics.median(x['artifact_bytes'] for x in rows)),
                        'phases_seconds':{k:round(statistics.median(x['phases_seconds'][k] for x in rows),3) for k in rows[0]['phases_seconds']}}
    base=medians['zip3']['transport_seconds']
    for row in medians.values():row['reduction_percent']=round(100*(base-row['transport_seconds'])/base,2)
    report={'scope':'same hosted runner, real Actions artifact upload and download; two repetitions in reversed order; step scheduling overhead included; no Pages publication or source rebuild',
            'source_producer':'170b1da51419a8000d9468d5195b607f8b30d56c916b2c9a845bb8630fa17679',
            'baseline':'zip3','equivalent':True,'medians':medians,'trials':trials,
            'note':'Use actual transport time plus metadata visibility and artifact size; do not assume zstd improves deployment overall. This is the catalog handoff only.'}
    save(output,report);print(json.dumps(report,ensure_ascii=False,indent=2))
def main():
    p=argparse.ArgumentParser();s=p.add_subparsers(dest='cmd',required=True)
    m=s.add_parser('mark');m.add_argument('path',type=Path);m.add_argument('key')
    f=s.add_parser('finish')
    f.add_argument('path',type=Path);f.add_argument('mode');f.add_argument('artifact',type=Path);f.add_argument('restored',type=Path);f.add_argument('reference',type=Path);f.add_argument('producer')
    q=s.add_parser('summary');q.add_argument('directory',type=Path);q.add_argument('output',type=Path)
    a=p.parse_args()
    if a.cmd=='mark':mark(a.path,a.key)
    elif a.cmd=='finish':finish(a.path,a.mode,a.artifact,a.restored,a.reference,a.producer)
    else:summary(a.directory,a.output)
if __name__=='__main__':main()
