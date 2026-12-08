"""Paired production cold-build comparison on the same pinned source inputs.
All logical SQLite rows, schemas, status summaries and public shard bytes must match.
"""
import argparse, hashlib, json, resource, shutil, statistics, subprocess, sys, time
from pathlib import Path

BASELINE='a2e4f96befb3c9918cda204f42cfcbfebc776d61'
SOURCE_SHA='18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'
EXAMPLES_SHA='0c27a0f4e78d48dc5951664859caf95e7ed8ac51f764497b86305f94e0d89d20'
ENTRIES=219427

def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')

def verify_chinese_revisions(repo,output,manifest):
    """Reconstruct correction evidence independently of the exporter module."""
    input_path=repo/'scripts'/'chinese-revisions.json'
    fields=('chineseRevisionCount','chineseRevisionEntryCount')
    enabled=input_path.is_file() or (repo/'scripts'/'chinese_revisions.py').is_file() or any(k in manifest for k in fields)
    if not enabled:return None
    if not all(k in manifest and type(manifest[k]) is int and manifest[k]>=0 for k in fields):
        raise ValueError('revision manifest counts missing or invalid')
    input_bytes=input_path.read_bytes()
    inputs=json.loads(input_bytes)
    if not isinstance(inputs,list):raise ValueError('revision input must be an array')
    base=output/manifest['version']
    rows=json.loads((base/'chinese-revisions.json').read_text())
    if not isinstance(rows,list):raise ValueError('revision sidecar must be an array')
    expected={};shards={}
    for r in inputs:
        eid=r['id'];src=r['source'];sense=src['sense'];translation=src['translation']
        no=sense['id'];source_sense=translation['source_sense'];key=(eid,no,source_sense)
        if (type(eid) is not int or eid<=0 or type(no) is not int or no<=0
            or type(source_sense) is not int or source_sense<0
            or type(translation['master_sense']) is not int or translation['master_sense']!=no
            or translation['source_id']!=str(eid)):
            raise ValueError('revision input source identity mismatch')
        if key in expected:raise ValueError('duplicate revision input target')
        if r['method']!='ai_assisted' or r['reviewStatus']!='unreviewed':
            raise ValueError('revision must retain AI-assisted unreviewed provenance')
        original=[g['text'] for g in translation['glosses']]
        if not original or any(not isinstance(g,str) or not g.strip() for g in original):
            raise ValueError('revision original Chinese missing')
        # Check the actual frozen public source as well as its input hash. No
        # import of chinese_revisions is used by this independent verifier.
        shard=eid%1024
        if shard not in shards:shards[shard]=json.loads((base/'entries'/f'{shard}.json').read_text())
        entries=[e for e in shards[shard] if e['id']==eid]
        if len(entries)!=1:raise ValueError('revision original entry missing or duplicated')
        entry=entries[0]
        senses=[s for s in entry['senses'] if s['id']==no]
        translations=[t for t in entry.get('translations',[]) if t['master_sense']==no
                      and t['source_id']==str(eid) and t['source_sense']==source_sense]
        if len(senses)!=1 or len(translations)!=1:
            raise ValueError('revision original sense/translation missing or duplicated')
        source={'forms':entry['forms'],'readings':entry['readings'],
                'sense':senses[0],'translation':translations[0]}
        canonical=lambda value:json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
        if canonical(source)!=canonical(src):raise ValueError('revision frozen source changed')
        source_bytes=canonical({'id':eid,'source':src})
        expected[key]={'id':eid,'sense':no,'sourceId':str(eid),'sourceSense':source_sense,
                       'sourceHash':hashlib.sha256(source_bytes).hexdigest(),
                       'originalGlosses':original,'glosses':r['glosses'],'source':'Tomoshi',
                       'method':r['method'],'reviewStatus':r['reviewStatus'],
                       'reason':r['reason'],'evidence':r['evidence']}
    ordered=[expected[k] for k in sorted(expected)]
    if rows!=ordered:raise ValueError('frozen revision input not fully and exactly published')
    entry_count=len({r['id'] for r in rows})
    if len(rows)!=manifest['chineseRevisionCount'] or entry_count!=manifest['chineseRevisionEntryCount']:
        raise ValueError('revision counts differ')
    return {'count':len(rows),'entries':entry_count,'source_bindings_verified':len(expected),
            'sha256':hashlib.sha256(encode(rows)).hexdigest(),
            'input_sha256':hashlib.sha256(input_bytes).hexdigest()}

def core_evidence(e):
    """Strip only independently checked extension data, preserving all core gates."""
    result=dict(e);manifest=dict(result['public_manifest']);version=manifest['version']
    excluded={'manifest.json',version+'/chinese-references.json',
              version+'/chinese-supplements.json',version+'/chinese-revisions.json'}
    result['public_files']={k.removeprefix(version+'/'):v for k,v in result['public_files'].items() if k not in excluded}
    for k in ('version','bytes','chineseReferenceCount','chineseReferenceOnlyCount',
              'chineseCandidateCount','chineseSupplementCount','chineseSupplementEntryCount',
              'chineseRevisionCount','chineseRevisionEntryCount'):
        manifest.pop(k,None)
    result['public_manifest']=manifest
    for k in ('chinese_references','chinese_candidates','chinese_supplements','chinese_revisions'):
        result.pop(k,None)
    return result

def comparison_inputs(reference,candidate):
    extras=('chinese_references','chinese_candidates','chinese_supplements','chinese_revisions')
    extensions={k:k not in reference and k in candidate for k in extras}
    if any(extensions.values()):
        # New layers may be added, but every already-existing independent
        # reference, proposal, supplement or correction proof must still match.
        for k in extras:
            if k in reference and reference[k]!=candidate.get(k):
                raise ValueError('existing Chinese data changed: '+k)
        return core_evidence(reference),core_evidence(candidate),extensions
    return reference,candidate,extensions

def fingerprint(db):
    schema=[list(r) for r in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name")]
    tables={}
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        if not name.isidentifier():raise ValueError('unexpected table name')
        h=hashlib.sha256();count=0
        for row in db.execute('SELECT * FROM "'+name+'" ORDER BY rowid'):
            h.update(encode(list(row)));h.update(b'\n');count+=1
        tables[name]={'rows':count,'sha256':h.hexdigest()}
    return {'schema_sha256':hashlib.sha256(encode(schema)).hexdigest(),'tables':tables}

def validate_db(db):
    if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
        raise ValueError('database integrity failed')
    return fingerprint(db)

def single(repo,source,tomoshi,work,producer,layer_cache=None):
    sys.path.insert(0,str(repo.resolve()))
    from scripts import vocab,examples,catalog,public_catalog
    from contextlib import closing
    import sqlite3
    work.mkdir(parents=True,exist_ok=False)
    master=work/'master.sqlite';example=work/'examples.sqlite';output=work/'public'
    phase={};evidence={}; validation_seconds=0.0
    if (repo/'scripts'/'production_build.py').is_file():
        from scripts import production_build
        expected_references=None
        reference_only=None
        def observe(m,x,z):
            nonlocal expected_references,reference_only
            for name,path in [('master',m),('examples',x),('chinese_sidecar',z)]:
                with closing(sqlite3.connect(path)) as db:evidence[name]=validate_db(db)
            # Independently reconstruct the allowed entry-level references
            # from the verified sidecar, not from the exporter's collector.
            if (repo/'scripts'/'chinese_references.py').is_file():
                grouped={}
                with closing(sqlite3.connect(z)) as db:
                    for eid,sid,method,no,master_sense,status,raw in db.execute("SELECT l.ent_seq,l.source_id,l.method,t.source_sense,t.master_sense,t.status,t.glosses_json FROM translations t JOIN entry_links l USING(source_id) ORDER BY l.ent_seq,t.source_sense"):
                        if method!='id_and_form' or eid is None or str(eid)!=sid or master_sense is not None or status not in ('unmatched','ambiguous','restricted_review'):continue
                        texts=[g['text'] for g in json.loads(raw) if g['text'].strip()]
                        if texts:grouped.setdefault(eid,[]).append({'sourceSense':no,'status':status,'glosses':texts})
                    aligned={r[0] for r in db.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE t.status='aligned_candidate'")}
                expected_references=[{'id':eid,'references':refs} for eid,refs in grouped.items()]
                reference_only=len(grouped.keys()-aligned)
        kwargs={'layer_cache':layer_cache} if layer_cache is not None else {}
        report=production_build.build(source,tomoshi,work,output,producer,workers=2,expected_entries=ENTRIES,inspect_databases=observe,**kwargs)
        inventory=json.loads((output/public_catalog.INVENTORY).read_text())
        manifest=report['manifest']
        if expected_references is not None:
            actual=json.loads((output/manifest['version']/'chinese-references.json').read_text())
            stripped=[{'id':row['id'],'references':[{k:v for k,v in ref.items() if k!='candidate'} for ref in row['references']]} for row in actual]
            if stripped!=expected_references or manifest['chineseReferenceCount']!=len(actual) or manifest['chineseReferenceOnlyCount']!=reference_only:
                raise ValueError('Chinese reference source/count mismatch')
            example=next((r for r in actual if r['id']==1400800),None)
            if example is None or not any('互；相；共；同' in r['glosses'] for r in example['references']):
                raise ValueError('expected 相 reference absent')
            evidence['chinese_references']={'count':len(actual),'reference_only':reference_only,
                 'sha256':hashlib.sha256(encode(stripped)).hexdigest(),'sample':next(r for r in stripped if r['id']==1400800)}
            if 'chineseCandidateCount' in manifest:
                candidates=[(row['id'],ref['sourceSense'],ref['candidate']) for row in actual for ref in row['references'] if 'candidate' in ref]
                # The independently run frozen-source audit found 174 proposals
                # across 168 entries; none were automatically aligned.
                if len(candidates)!=manifest['chineseCandidateCount'] or len(candidates)!=174 or len({r[0] for r in candidates})!=168:
                    raise ValueError('candidate count differs from frozen independent audit')
                sample=next((p for eid,i,p in candidates if eid==1400800 and i==0),None)
                if sample!={'sense':1,'method':'overlap_review','sharedGlosses':['mutually','together']}:
                    raise ValueError('相 candidate differs from audit')
                evidence['chinese_candidates']={'count':len(candidates),'entries':len({r[0] for r in candidates}),'sha256':hashlib.sha256(encode(candidates)).hexdigest(),'sample':sample}
        if 'chineseSupplementCount' in manifest:
            rows=json.loads((output/manifest['version']/'chinese-supplements.json').read_text())
            if len(rows)!=manifest['chineseSupplementCount'] or len({r['id'] for r in rows})!=manifest['chineseSupplementEntryCount']:raise ValueError('supplement counts differ')
            sample=next((r for r in rows if r['id']==1400800 and r['sense']==2),None)
            if not sample or sample['glosses']!=['增添庄重、郑重或正式的语气'] or sample['source']!='JMdict':raise ValueError('相 supplemental sense absent')
            approved=json.loads((repo/'scripts'/'chinese-supplements.json').read_text())
            expected={}
            for r in approved:
                key=(r['id'],r['source']['sense']['id'])
                source_bytes=json.dumps({'id':r['id'],'source':r['source']},ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')
                expected[key]={'id':key[0],'sense':key[1],'sourceHash':hashlib.sha256(source_bytes).hexdigest(),'glosses':r['glosses'],'source':'JMdict','method':r['method'],'reviewStatus':r['reviewStatus']}
            if len(expected)!=len(approved) or rows!=[expected[k] for k in sorted(expected)]:raise ValueError('frozen supplement input not fully published')
            first=next((r for r in rows if r['id']==1400800 and r['sense']==1),None)
            if not first or first['glosses']!=['相互；共同；彼此；同等地']:raise ValueError('相 sense 1 supplement absent')
            evidence['chinese_supplements']={'count':len(rows),'entries':len({r['id'] for r in rows}),'sha256':hashlib.sha256(encode(rows)).hexdigest(),'sample':sample,'sample_sense1':first}
        revision_evidence=verify_chinese_revisions(repo,output,manifest)
        if revision_evidence is not None:evidence['chinese_revisions']=revision_evidence
        checks=[]
        for _ in range(3):
            t=time.perf_counter()
            checked=public_catalog.check(output,producer)
            if checked!=report['summary']:raise ValueError('cache verification summary mismatch')
            checks.append(round(time.perf_counter()-t,3))
        report['phase_seconds']['cache_check_median']=round(statistics.median(checks),3)
        evidence.update({'translation_statuses':report['translation_statuses'],'note_statuses':report['note_statuses'],
                         'public_files':inventory['files'],'public_manifest':report['manifest'],
                         'master_counts':report['master_counts'],'example_counts':report['example_counts']})
        return {'phase_seconds':report['phase_seconds'],'workers':report['workers'],'cache_check_runs_seconds':checks,'layer_reuse':report.get('layer_reuse'),
                'peak_process_rss_including_validation_mib':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
                'peak_child_rss_mib':round(resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss/1024,2),
                'sqlite_source_id':sqlite3.connect(':memory:').execute('select sqlite_source_id()').fetchone()[0],
                'public_summary':report['summary'],'evidence':evidence}
    def measure(name,fn,*args,**kwargs):
        start=time.perf_counter()
        result=fn(*args,**kwargs)
        phase[name]=time.perf_counter()-start
        return result
    master_counts=measure('master_build',vocab.build,source/'JMdict_NG.gz',master,ENTRIES)
    example_counts=measure('examples_build',examples.build,master,source/'JMdict_e_NG_examp.gz',example)
    original_import=catalog.import_translations
    original_notes=catalog.import_notes
    original_open=catalog.open_tomoshi
    def translations(*args,**kwargs):
        links,counts,statuses=measure('tomoshi_translation_alignment',original_import,*args,**kwargs)
        evidence['translation_statuses']={'entry_links':counts,'sense_statuses':statuses}
        return links,counts,statuses
    def notes(*args,**kwargs):
        counts,links=measure('tomoshi_notes',original_notes,*args,**kwargs)
        evidence['note_statuses']={'counts':counts,'links':links}
        return counts,links
    def open_tomoshi(master_db,source_db,db):
        nonlocal validation_seconds
        measure('tomoshi_total',original_open,master_db,source_db,db)
        t=time.perf_counter()
        evidence['chinese_sidecar']=validate_db(db)
        validation_seconds+=time.perf_counter()-t
    catalog.import_translations=translations;catalog.import_notes=notes;catalog.open_tomoshi=open_tomoshi
    try:
        manifest=measure('public_export_including_tomoshi',catalog.export,master,output,example,tomoshi)
    finally:
        catalog.import_translations=original_import;catalog.import_notes=original_notes;catalog.open_tomoshi=original_open
    phase['public_export_including_tomoshi']-=validation_seconds
    phase['public_export_excluding_tomoshi']=phase['public_export_including_tomoshi']-phase['tomoshi_total']
    seal=measure('seal',public_catalog.seal,output,producer)
    phase['cold_build_total']=sum(phase[k] for k in ('master_build','examples_build','public_export_including_tomoshi','seal'))
    for name,path in [('master',master),('examples',example)]:
        with closing(sqlite3.connect(path)) as db:
            evidence[name]=validate_db(db)
    inventory=json.loads((output/public_catalog.INVENTORY).read_text())
    evidence['public_files']=inventory['files']
    evidence['public_manifest']=manifest
    evidence['master_counts']=master_counts
    evidence['example_counts']=example_counts
    return {'phase_seconds':{k:round(v,3) for k,v in phase.items()},
            'peak_process_rss_including_validation_mib':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
            'sqlite_source_id':sqlite3.connect(':memory:').execute('select sqlite_source_id()').fetchone()[0],
            'public_summary':seal,'evidence':evidence}

def invoke(root,source,tomoshi,work,producer,layer_cache=None,retain_public=None):
    path=work.with_suffix('.result.json')
    args=[sys.executable,__file__,'--single',str(root),str(source),str(tomoshi),str(work),producer,str(path)]
    if layer_cache is not None:args.append(str(layer_cache))
    subprocess.run(args,check=True)
    result=json.loads(path.read_text());path.unlink()
    if retain_public is not None:
        retain_public.parent.mkdir(parents=True,exist_ok=True)
        shutil.move(str(work/'public'),str(retain_public))
    shutil.rmtree(work)
    return result

def main():
    if len(sys.argv)>1 and sys.argv[1]=='--single':
        _,_,root,source,tomoshi,work,producer,out,*cache=sys.argv
        r=single(Path(root),Path(source),Path(tomoshi),Path(work),producer,Path(cache[0]) if cache else None)
        Path(out).write_text(json.dumps(r,ensure_ascii=False))
        print('Completed',root,json.dumps(r['phase_seconds']),flush=True)
        return
    p=argparse.ArgumentParser()
    p.add_argument('--baseline',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--tomoshi',type=Path,required=True)
    p.add_argument('--work',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--candidate-producer',required=True);p.add_argument('--baseline-producer',required=True);p.add_argument('--retain-candidate',type=Path);a=p.parse_args()
    a.work.mkdir(parents=True,exist_ok=True)
    for name,expected in [('JMdict_NG.gz',SOURCE_SHA),('JMdict_e_NG_examp.gz',EXAMPLES_SHA)]:
        with (a.source/name).open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=expected:raise ValueError('unexpected frozen source: '+name)
    results={}
    for mode,root,producer in [('baseline',a.baseline,a.baseline_producer),('candidate',a.candidate,a.candidate_producer)]:
        results[mode]=invoke(root.resolve(),a.source.resolve(),a.tomoshi.resolve(),(a.work/mode).resolve(),producer,retain_public=a.retain_candidate if mode=='candidate' else None)
    reference=results['baseline'].pop('evidence');candidate=results['candidate'].pop('evidence')
    # Independently verified sidecars may extend the public format. Existing
    # entry/index bytes, database fingerprints and pre-existing extras stay exact.
    left,right,extensions=comparison_inputs(reference,candidate)
    extended=any(extensions.values())
    different=[k for k in left.keys()|right.keys() if left.get(k)!=right.get(k)]
    equivalent=not different and results['baseline']['sqlite_source_id']==results['candidate']['sqlite_source_id']
    changes={k:round(100*(results['baseline']['phase_seconds'][k]-results['candidate']['phase_seconds'][k])/results['baseline']['phase_seconds'][k],2)
             for k in results['baseline']['phase_seconds'] if k in results['candidate']['phase_seconds'] and results['baseline']['phase_seconds'][k]>0}
    report={'scope':'one paired full production cold build on the same runner, identical source archives; network and CI deployment excluded; candidate uses actual parallel production entry point',
            'baseline_commit':BASELINE,'source_sha256':SOURCE_SHA,'examples_sha256':EXAMPLES_SHA,
            'python':sys.version,'equivalent':equivalent,'different':different,'runs':results,'reduction_percent':changes,
            'public_file_count':len(reference['public_files']),'candidate_public_file_count':len(candidate['public_files']),'reference_extension':candidate.get('chinese_references'),'candidate_extension':candidate.get('chinese_candidates'),'supplement_extension':candidate.get('chinese_supplements'),'revision_extension':candidate.get('chinese_revisions'),'comparison_scope':'existing entry/index bytes, DB fingerprints and existing Chinese extras unchanged; added sidecars independently verified' if extended else 'exact full public and DB equality','master':reference['master'],'examples':reference['examples'],
            'chinese_sidecar':reference['chinese_sidecar'],'translation_statuses':reference['translation_statuses'],'note_statuses':reference['note_statuses']}
    if (a.candidate/'scripts'/'layer_cache.py').is_file() and equivalent:
        layers=(a.work/'layers').resolve()
        scenarios={}
        expected={'seed':{'master':False,'examples':False,'chinese':False},
                  'warm':{'master':True,'examples':True,'chinese':True},
                  'partial':{'master':True,'examples':False,'chinese':True}}
        for scenario in expected:
            if scenario=='partial':shutil.rmtree(layers/'examples')
            r=invoke(a.candidate.resolve(),a.source.resolve(),a.tomoshi.resolve(),(a.work/scenario).resolve(),a.candidate_producer,layers)
            observed=r.pop('evidence')
            if observed!=candidate:
                raise RuntimeError('layer '+scenario+' output differs: '+str([k for k in candidate.keys()|observed.keys() if candidate.get(k)!=observed.get(k)]))
            if r['layer_reuse']!=expected[scenario]:raise RuntimeError('unexpected cache reuse: '+scenario)
            scenarios[scenario]=r
        report['layer_cache_scenarios']=scenarios
        report['layer_cache_bytes']={kind:sum(p.stat().st_size for p in (layers/kind).rglob('*') if p.is_file()) for kind in ('master','examples','chinese')}
        base=results['candidate']['phase_seconds']['cold_build_total']
        report['layer_cache_reduction_percent']={k:round(100*(base-v['phase_seconds']['cold_build_total'])/base,2) for k,v in scenarios.items()}
        report['layer_cache_scope']='local content-addressed layers on same runner; includes hashing and SQLite checks; excludes Actions remote cache upload/download; fresh public export every scenario'
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not equivalent:raise RuntimeError('output equivalence failed: '+str(different))

if __name__=='__main__':main()
