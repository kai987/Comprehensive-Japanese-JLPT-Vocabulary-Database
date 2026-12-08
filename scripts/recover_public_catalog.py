"""One-time recovery of the exact, previously deployed public catalog, with kana indexing."""
import argparse,hashlib,json,shutil,tarfile,tempfile,zipfile
from pathlib import Path,PurePosixPath
try:
    from .kana_index import collect_kana,shard_name
    from .pos_index import entry_groups,write_pos_index
    from .public_catalog import seal,check,MAX_BYTES,require,hash_file
    from .chinese_corrections import load as load_corrections
except ImportError:
    from kana_index import collect_kana,shard_name
    from pos_index import entry_groups,write_pos_index
    from public_catalog import seal,check,MAX_BYTES,require,hash_file
    from chinese_corrections import load as load_corrections

# From the successful deployment log and Actions artifact API (2026-12-07).
SEED_RUN=47755180492
SEED_ARTIFACT=16033146084
SEED_DIGEST='c80774a1d9796d21c736e687abdab6db05909fff4cd1c3b58a02f21ef7ede0aa'
SEED_VERSION='6b42e0898d5586d64b8f'
SEED_SNAPSHOT='18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'
SEED_COUNTS={'entries':219427,'levelCount':7777,'chineseCount':216344,'exampleCount':28944}

def dump(path,data):
    path.write_text(json.dumps(data,ensure_ascii=False,separators=(',',':')),encoding='utf-8')

def extract(seed,output):
    require(hash_file(seed)['sha256']==SEED_DIGEST,'prior artifact digest mismatch')
    total=0;seen=set()
    with zipfile.ZipFile(seed) as z:
        members=[i for i in z.infolist() if not i.is_dir()]
        require(len(members)==1 and members[0].filename in ('artifact.tar','artifact.tar.gz'),'unexpected Pages artifact layout')
        require(members[0].file_size<=MAX_BYTES+64*1024*1024,'artifact too large')
        with z.open(members[0]) as stream,tarfile.open(fileobj=stream,mode='r|*') as t:
            for m in t:
                path=PurePosixPath(m.name)
                require(not path.is_absolute() and '..' not in path.parts,'unsafe artifact path')
                if not path.parts or path.parts[0]!='data':continue
                require(m.isfile() or m.isdir(),'unsafe artifact data entry')
                rel=PurePosixPath(*path.parts[1:])
                if not rel.parts:require(m.isdir(),'data must be directory');continue
                if m.isdir():continue
                require(rel.suffix=='.json','unexpected non-JSON data')
                require(rel not in seen,'duplicate archive member');seen.add(rel)
                total+=m.size;require(total<=MAX_BYTES,'artifact exceeds catalog size limit')
                dest=output.joinpath(*rel.parts);dest.parent.mkdir(parents=True,exist_ok=True)
                with t.extractfile(m) as src,dest.open('xb') as dst:shutil.copyfileobj(src,dst,1024*1024)

def reindex(root,producer,today=None):
    p=root/'manifest.json';m=json.loads(p.read_text(encoding='utf-8'))
    require(m.get('mode')=='public' and m.get('version')==SEED_VERSION and m.get('snapshot')==SEED_SNAPSHOT and m.get('created')=='2026-12-07','wrong recovery snapshot')
    require(all(m.get(k)==v for k,v in SEED_COUNTS.items()),'wrong seed counts')
    old=root/SEED_VERSION; levels={}; pos_tags={}; seen=set()
    def pairs():
        for path in sorted((old/'entries').glob('*.json')):
            for row in json.loads(path.read_text(encoding='utf-8')):
                eid=row['id'];require(eid not in seen,'duplicate entry');seen.add(eid)
                pos_tags[eid]=entry_groups(row)
                tags=row.get('levels',[]);require(len(tags)<=1,'ambiguous public level')
                if tags:levels[eid]=tags[0]['level']
                for pair in row['pairs']:yield eid,pair['form'],pair['reading']
    index=collect_kana(pairs())
    require(len(seen)==m['entries'],'seed entry count mismatch')
    require({r[0] for rows in index.values() for r in rows}==seen,'kana coverage mismatch')
    require(len(levels)==m['levelCount'],'seed level count mismatch')
    new=hashlib.sha256((SEED_VERSION+':kana-pos-recovery:'+producer).encode()).hexdigest()[:20]
    dest=root/new;old.rename(dest);(dest/'kana').mkdir()
    for g,rows in index.items():dump(dest/'kana'/shard_name(g),[(*r,levels.get(r[0],'')) for r in rows])
    pos_counts=write_pos_index(dest,index,pos_tags,levels)
    m.update(version=new,posIndex=True,posCounts=pos_counts,kanaIndex=True,kanaCounts={g:len(rows) for g,rows in index.items()},
             recovery={'kind':'previous-public-artifact','run_id':SEED_RUN,'artifact_id':SEED_ARTIFACT,'original_version':SEED_VERSION,'artifact_sha256':SEED_DIGEST},
             modifications=m['modifications']+' Added gojuon and POS browsing indices from existing valid reading/form pairs and source sense codes; original snapshot unchanged.')
    dump(p,m)
    return seal(root,producer,today)

def recover(seed,output,producer):
    seed,output=Path(seed),Path(output)
    if output.exists():raise FileExistsError(output)
    # This fixed legacy artifact predates correction provenance. Reindexing it
    # cannot establish that the currently registered Chinese revisions applied.
    # Fail before staging/sealing instead of relabelling old glosses as current.
    require(not load_corrections(),'Legacy seed recovery cannot apply registered Chinese revisions; rebuild from verified sources or a matching catalog cache. The last successful deployment remains unchanged.')
    output.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix='recover-',dir=output.parent))
    try:
        extract(seed,temp);r=reindex(temp,producer);check(temp,producer)
        if output.exists():raise FileExistsError(output)
        temp.rename(output);return r
    finally:
        if temp.exists():shutil.rmtree(temp)

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('seed');p.add_argument('output');p.add_argument('producer');a=p.parse_args()
    print(json.dumps(recover(a.seed,a.output,a.producer),ensure_ascii=False))
if __name__=='__main__':main()
