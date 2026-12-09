"""Paired production cold-build comparison on the same pinned source inputs.
All rows, schemas and public bytes match after independently verified Chinese
revisions and candidate-policy changes are reversed in a comparison copy.
"""
import argparse, hashlib, json, resource, shutil, statistics, subprocess, sys, time
from contextlib import contextmanager
from pathlib import Path
from chinese_correction_audit import CorrectionAudit,file_info
from chinese_matching_audit import MatchingAudit,LEGACY,CURRENT
from historical_context import verified_sources,catalog_context,validation as frozen_validation
from paged_catalog_audit import audit as audit_paged_catalog

BASELINE='a2e4f96befb3c9918cda204f42cfcbfebc776d61'
SOURCE_SHA='18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66'
EXAMPLES_SHA='0c27a0f4e78d48dc5951664859caf95e7ed8ac51f764497b86305f94e0d89d20'
TOMOSHI_SHA='86d95f8f0760ce6cc8505c467c6b5613010a3ba8a0ea4c9e9427eb521f0e29bc'
PUBLISHED_V2_SHA='2f83942a7f02899724741ffa13441fb2be8450ec327c4afe0b58abf6f649d62d'
ENTRIES=219427

@contextmanager
def audit_timing(seconds,name):
    """Record successful audit stages separately from deterministic evidence."""
    started=time.perf_counter()
    yield
    seconds[name]=round(seconds.get(name,0.0)+time.perf_counter()-started,3)

def encode(value):
    return json.dumps(value,ensure_ascii=False,separators=(',',':')).encode('utf-8')

def evidence_digest(value):
    return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')).hexdigest()

def fingerprint(db):
    schema=[list(r) for r in db.execute("SELECT type,name,tbl_name,sql FROM sqlite_master WHERE sql IS NOT NULL ORDER BY type,name")]
    tables={}
    encode_row=json.JSONEncoder(ensure_ascii=False,separators=(',',':')).encode
    for (name,) in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
        if not name.isidentifier():raise ValueError('unexpected table name')
        h=hashlib.sha256();count=0
        for row in db.execute('SELECT * FROM "'+name+'" ORDER BY rowid'):
            h.update(encode_row(list(row)).encode('utf-8'));h.update(b'\n');count+=1
        tables[name]={'rows':count,'sha256':h.hexdigest()}
    return {'schema_sha256':hashlib.sha256(encode(schema)).hexdigest(),'tables':tables}

def validate_db(db):
    if db.execute('PRAGMA foreign_key_check').fetchone() or db.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
        raise ValueError('database integrity failed')
    return fingerprint(db)

def candidate_summary(rows):
    candidates=[(row['id'],ref['sourceSense'],ref['candidate']) for row in rows for ref in row['references'] if 'candidate' in ref]
    return {'count':len(candidates),'entries':len({r[0] for r in candidates}),
            'sha256':hashlib.sha256(encode(candidates)).hexdigest(),
            'sample':next((p for eid,i,p in candidates if eid==1400800 and i==0),None)}

def single(repo,source,tomoshi,work,producer,layer_cache=None,matching_policy=CURRENT,*,frozen_lock,export_cache=None,japanese_sources=None):
    audit_seconds={}
    with audit_timing(audit_seconds,'source_verification'):
        frozen=verified_sources(source,frozen_lock)
        if frozen['files']['JMdict_NG.gz']['sha256']!=SOURCE_SHA or frozen['files']['JMdict_e_NG_examp.gz']['sha256']!=EXAMPLES_SHA:
            raise ValueError('benchmark requires its declared frozen source pair')
        if file_info(tomoshi)['sha256']!=TOMOSHI_SHA:raise ValueError('unexpected frozen Tomoshi source')
    sys.path.insert(0,str(repo.resolve()))
    from scripts import public_catalog
    with catalog_context(public_catalog,frozen) as validation_options:
        result=_single(repo,source,tomoshi,work,producer,layer_cache,matching_policy,validation_options,export_cache,japanese_sources)
        result['audit_seconds']={**audit_seconds,**result['audit_seconds']}
        return result

def _single(repo,source,tomoshi,work,producer,layer_cache,matching_policy,validation_options,export_cache=None,japanese_sources=None):
    sys.path.insert(0,str(repo.resolve()))
    from scripts import vocab,examples,catalog,public_catalog
    from contextlib import closing
    import sqlite3
    work.mkdir(parents=True,exist_ok=False)
    master=work/'master.sqlite';example=work/'examples.sqlite';output=work/'public'
    phase={};evidence={};audit_seconds={}; validation_seconds=0.0
    correction_path=repo/'scripts'/'chinese-corrections.json'
    correction_audit=None
    if correction_path.is_file():
        with audit_timing(audit_seconds,'chinese_correction_inputs'):
            correction_audit=CorrectionAudit(tomoshi,correction_path)
    if (repo/'scripts'/'production_build.py').is_file():
        from scripts import production_build
        expected_references=None
        reference_only=None
        matching_audit=None
        def observe(m,x,z):
            nonlocal expected_references,reference_only,matching_audit
            for name,path in [('master',m),('examples',x),('chinese_sidecar',z)]:
                with audit_timing(audit_seconds,'db_'+name+'_integrity_fingerprint'):
                    with closing(sqlite3.connect(path)) as db:evidence[name]=validate_db(db)
            if correction_audit is not None:
                with audit_timing(audit_seconds,'chinese_sidecar_corrections'):
                    with closing(sqlite3.connect(z)) as db:
                        normalized,proof=correction_audit.verify_sidecar(db,fingerprint)
                    evidence['chinese_sidecar_normalized']=normalized
                    evidence['chinese_corrections']=proof
            # Independently reconstruct the allowed entry-level references
            # from the verified sidecar, not from the exporter's collector.
            if (repo/'scripts'/'chinese_references.py').is_file():
                with audit_timing(audit_seconds,'chinese_reconstruction'):
                    matching_audit=MatchingAudit(m,tomoshi,z,matching_policy)
                    grouped={}
                    with closing(sqlite3.connect(z)) as db:
                        for eid,sid,method,no,master_sense,status,raw,review_status in db.execute("SELECT l.ent_seq,l.source_id,l.method,t.source_sense,t.master_sense,t.status,t.glosses_json,t.review_status FROM translations t JOIN entry_links l USING(source_id) ORDER BY l.ent_seq,t.source_sense"):
                            if method!='id_and_form' or eid is None or str(eid)!=sid or master_sense is not None or status not in ('unmatched','ambiguous','restricted_review'):continue
                            texts=[g['text'] for g in json.loads(raw) if g['text'].strip()]
                            if texts:
                                reference={'sourceSense':no,'status':status,'glosses':texts}
                                if review_status=='ai_revised_unreviewed':reference['reviewStatus']=review_status
                                grouped.setdefault(eid,[]).append(reference)
                        aligned={r[0] for r in db.execute("SELECT DISTINCT l.ent_seq FROM translations t JOIN entry_links l USING(source_id) WHERE t.status='aligned_candidate'")}
                    expected_references=[{'id':eid,'references':refs} for eid,refs in grouped.items()]
                    reference_only=len(grouped.keys()-aligned)
        kwargs={**validation_options,**({'layer_cache':layer_cache} if layer_cache is not None else {})}
        if export_cache is not None:kwargs['export_cache']=export_cache
        if japanese_sources is not None:kwargs['japanese_sources']=japanese_sources
        report=production_build.build(source,tomoshi,work,output,producer,workers=2,expected_entries=ENTRIES,inspect_databases=observe,**kwargs)
        inventory=json.loads((output/public_catalog.INVENTORY).read_text())
        manifest=report['manifest']
        with audit_timing(audit_seconds,'paged_catalog'):
            paging=audit_paged_catalog(output,manifest,inventory['files'])
        if paging['file_count']:evidence['paging_verification']=paging
        if manifest.get('japaneseIndex')==1:
            from japanese_catalog_audit import audit as audit_japanese_catalog
            if japanese_sources is None:raise ValueError('Japanese source proof required')
            with audit_timing(audit_seconds,'japanese_catalog'):
                evidence['japanese_verification']=audit_japanese_catalog(output,manifest,inventory['files'],japanese_sources)
            from japanese_learning_audit import audit as audit_japanese_learning
            with audit_timing(audit_seconds,'japanese_learning'):
                learning=audit_japanese_learning(output,manifest,inventory['files'],
                    registry_path=repo/'scripts'/'japanese-learning.json',editorial_path=repo/'scripts'/'japanese-supplements.json')
            if learning['file_count']:evidence['japanese_learning_verification']=learning
        if manifest.get('pitchAccent')==1:
            from pitch_accent_audit import audit as audit_pitch_accent
            with audit_timing(audit_seconds,'pitch_accent'):
                evidence['pitch_accent_verification']=audit_pitch_accent(output,manifest,inventory['files'],
                    source_path=repo/'scripts'/'pitch-accent-source.json',excerpt_path=repo/'scripts'/'pitch-accent-unidic.json')
        if expected_references is not None:
            with audit_timing(audit_seconds,'chinese_references_and_candidates'):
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
                    evidence['chinese_matching']=matching_audit.verify(actual,manifest['chineseCandidateCount'])
                    known_pair=manifest['snapshot']==SOURCE_SHA and file_info(tomoshi)['sha256']==TOMOSHI_SHA
                    if known_pair and evidence['chinese_matching']['v2_candidates_sha256']!=PUBLISHED_V2_SHA:
                        raise ValueError('frozen v2 policy differs from verified published candidates')
                    evidence['chinese_matching']['published_v2_digest_verified']=known_pair
                    evidence['chinese_candidates']=candidate_summary(actual)
        if 'chineseSupplementCount' in manifest:
            with audit_timing(audit_seconds,'chinese_supplements'):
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
        if correction_audit is not None:
            with audit_timing(audit_seconds,'chinese_public_corrections'):
                normalized,proof=correction_audit.normalize_public(output,inventory['files'])
                evidence['public_files_normalized']=normalized
                evidence['chinese_corrections']['public']=proof
                if 'chinese_references' in evidence:
                    restored=correction_audit.normalized_references
                    if restored is not None:
                        stripped=[{'id':row['id'],'references':[{k:v for k,v in ref.items() if k!='candidate'} for ref in row['references']]} for row in restored]
                        evidence['chinese_references_normalized']={**evidence['chinese_references'],
                            'sha256':hashlib.sha256(encode(stripped)).hexdigest(),'sample':next(r for r in stripped if r['id']==1400800)}
                    else:evidence['chinese_references_normalized']=evidence['chinese_references']
        if 'chinese_matching' in evidence:
            with audit_timing(audit_seconds,'chinese_candidate_normalization'):
                # Correction verification keeps its own proof and actual evidence.
                # Compose only the already verified candidate-field reversal with
                # its restored references; every other public byte stays compared.
                corrected=correction_audit.normalized_references if correction_audit is not None else None
                restored=matching_audit.restore_candidates(corrected if corrected is not None else actual)
                files=dict(evidence.get('public_files_normalized',inventory['files']))
                reference_path=manifest['version']+'/chinese-references.json'
                raw=encode(restored)
                files[reference_path]={'bytes':len(raw),'sha256':hashlib.sha256(raw).hexdigest()}
                evidence['public_files_normalized']=files
                evidence['chinese_candidates_normalized']=candidate_summary(restored)
                stripped=[{'id':row['id'],'references':[{k:v for k,v in ref.items() if k!='candidate'} for ref in row['references']]} for row in restored]
                evidence['chinese_references_normalized']={**evidence['chinese_references'],
                    'sha256':hashlib.sha256(encode(stripped)).hexdigest(),'sample':next(r for r in stripped if r['id']==1400800)}
                evidence['chinese_matching']['normalized_references_sha256']=files[reference_path]['sha256']
        checks=[]
        with audit_timing(audit_seconds,'catalog_cache_checks'):
            for _ in range(3):
                t=time.perf_counter()
                checked=public_catalog.check(output,producer,**validation_options)
                if checked!=report['summary']:raise ValueError('cache verification summary mismatch')
                checks.append(round(time.perf_counter()-t,3))
        report['phase_seconds']['cache_check_median']=round(statistics.median(checks),3)
        evidence.update({'translation_statuses':report['translation_statuses'],'note_statuses':report['note_statuses'],
                         'public_files':inventory['files'],'public_manifest':report['manifest'],
                         'master_counts':report['master_counts'],'example_counts':report['example_counts']})
        return {'phase_seconds':report['phase_seconds'],'audit_seconds':audit_seconds,'workers':report['workers'],'cache_check_runs_seconds':checks,'layer_reuse':report.get('layer_reuse'),
                'export_cache_reuse':report.get('export_cache_reuse'),'export_cache_key':report.get('export_cache_key'),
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
        with audit_timing(audit_seconds,'db_chinese_sidecar_integrity_fingerprint'):
            evidence['chinese_sidecar']=validate_db(db)
        validation_seconds+=time.perf_counter()-t
    catalog.import_translations=translations;catalog.import_notes=notes;catalog.open_tomoshi=open_tomoshi
    try:
        manifest=measure('public_export_including_tomoshi',catalog.export,master,output,example,tomoshi)
    finally:
        catalog.import_translations=original_import;catalog.import_notes=original_notes;catalog.open_tomoshi=original_open
    phase['public_export_including_tomoshi']-=validation_seconds
    phase['public_export_excluding_tomoshi']=phase['public_export_including_tomoshi']-phase['tomoshi_total']
    seal=measure('seal',public_catalog.seal,output,producer,**validation_options)
    phase['cold_build_total']=sum(phase[k] for k in ('master_build','examples_build','public_export_including_tomoshi','seal'))
    for name,path in [('master',master),('examples',example)]:
        with audit_timing(audit_seconds,'db_'+name+'_integrity_fingerprint'):
            with closing(sqlite3.connect(path)) as db:
                evidence[name]=validate_db(db)
    inventory=json.loads((output/public_catalog.INVENTORY).read_text())
    evidence['public_files']=inventory['files']
    evidence['public_manifest']=manifest
    evidence['master_counts']=master_counts
    evidence['example_counts']=example_counts
    return {'phase_seconds':{k:round(v,3) for k,v in phase.items()},'audit_seconds':audit_seconds,
            'peak_process_rss_including_validation_mib':round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,2),
            'sqlite_source_id':sqlite3.connect(':memory:').execute('select sqlite_source_id()').fetchone()[0],
            'public_summary':seal,'evidence':evidence}

def invoke(root,source,tomoshi,work,producer,layer_cache=None,retain_public=None,matching_policy=CURRENT,*,frozen_lock,export_cache=None,japanese_sources=None):
    path=work.with_suffix('.result.json')
    args=[sys.executable,__file__,'--single',str(root),str(source),str(tomoshi),str(work),producer,str(path),matching_policy,str(frozen_lock)]
    args.extend([str(layer_cache) if layer_cache is not None else '-',str(export_cache) if export_cache is not None else '-',str(japanese_sources) if japanese_sources is not None else '-'])
    started=time.perf_counter()
    subprocess.run(args,check=True)
    subprocess_wall_seconds=round(time.perf_counter()-started,3)
    result=json.loads(path.read_text());path.unlink()
    result['subprocess_wall_seconds']=subprocess_wall_seconds
    if retain_public is not None:
        retain_public.parent.mkdir(parents=True,exist_ok=True)
        shutil.move(str(work/'public'),str(retain_public))
    shutil.rmtree(work)
    return result

def comparison_evidence(evidence):
    """Use proved comparison copies without overwriting the actual evidence."""
    result=dict(evidence)
    for actual,normalized in [('chinese_sidecar','chinese_sidecar_normalized'),
                              ('public_files','public_files_normalized'),
                              ('chinese_references','chinese_references_normalized'),
                              ('chinese_candidates','chinese_candidates_normalized')]:
        if normalized in result:result[actual]=result.pop(normalized)
    result.pop('chinese_corrections',None)
    result.pop('chinese_matching',None)
    return result

def comparison_pair(reference,candidate):
    # Preserve actual evidence and independently verified comparison copies.
    # Every unregistered row/schema/file change remains an equivalence failure.
    reference_comparison=comparison_evidence(reference);candidate_comparison=comparison_evidence(candidate)
    def core(e):
        result=comparison_evidence(e);manifest=dict(result['public_manifest']);version=manifest['version']
        paging_proof=result.pop('paging_verification',{})
        proved_extensions=set(paging_proof.get('files',[]))
        japanese_proof=result.pop('japanese_verification',None)
        if japanese_proof is not None:
            proved_extensions.update(japanese_proof['files'])
            for key in ('japaneseIndex','japaneseBucketCount','japaneseEntryCount','japaneseDefinitionCount','japaneseCandidateCount','japaneseSupplementCount','japaneseReviewedCount'):manifest.pop(key,None)
        learning_proof=result.pop('japanese_learning_verification',None)
        if learning_proof is not None:
            expected=version+'/japanese-learning.json'
            if learning_proof.get('files')!=[expected] or learning_proof.get('file_count')!=1 or expected not in result['public_files']:
                raise ValueError('Japanese learning comparison proof does not identify its exact optional file')
            if learning_proof.get('files_sha256')!=evidence_digest({expected:result['public_files'][expected]}):
                raise ValueError('Japanese learning comparison proof differs from the actual file inventory')
            counts=learning_proof.get('counts',{})
            if any(type(manifest.get(key)) is not int for key in ('japaneseLearning','japaneseLearningEntryCount','japaneseLearningNoteCount')) or any(type(counts.get(key)) is not int for key in ('entry','note','reviewed')) or manifest.get('japaneseLearning')!=1 or counts.get('entry')!=manifest.get('japaneseLearningEntryCount') or counts.get('note')!=manifest.get('japaneseLearningNoteCount') or counts.get('reviewed')!=0:
                raise ValueError('Japanese learning comparison counts differ from the actual manifest')
            proved_extensions.add(expected)
            for key in ('japaneseLearning','japaneseLearningEntryCount','japaneseLearningNoteCount'):manifest.pop(key,None)
        pitch_proof=result.pop('pitch_accent_verification',None)
        if pitch_proof is not None:
            expected=[version+'/pitch-accent.json',version+'/pitch-accent-sources.json']
            if pitch_proof.get('files')!=expected or pitch_proof.get('file_count')!=2 or not all(path in result['public_files'] for path in expected):
                raise ValueError('Pitch accent comparison proof does not identify both exact files')
            if pitch_proof.get('files_sha256')!=evidence_digest({path:result['public_files'][path] for path in expected}):
                raise ValueError('Pitch accent comparison proof differs from the actual inventory')
            counts=pitch_proof.get('counts',{})
            if type(manifest.get('pitchAccent')) is not int or manifest['pitchAccent']!=1 or any(type(counts.get(k)) is not int or type(manifest.get('pitchAccent'+k.title()+'Count')) is not int or counts[k]!=manifest.get('pitchAccent'+k.title()+'Count') for k in ('entry','pattern','target')):
                raise ValueError('Pitch accent comparison counts differ from the actual manifest')
            proved_extensions.update(expected)
            for key in ('pitchAccent','pitchAccentEntryCount','pitchAccentPatternCount','pitchAccentTargetCount'):manifest.pop(key,None)
        result['public_files']={k.removeprefix(version+'/'):v for k,v in result['public_files'].items() if k not in ('manifest.json',version+'/chinese-references.json',version+'/chinese-supplements.json') and k not in proved_extensions}
        for k in ('version','bytes','chineseReferenceCount','chineseReferenceOnlyCount','chineseCandidateCount','chineseSupplementCount','chineseSupplementEntryCount'):manifest.pop(k,None)
        if paging_proof:
            for key in ('browseIndex','browseBlockSize','chineseIndex','chineseBucketCount'):manifest.pop(key,None)
        result['public_manifest']=manifest
        result.pop('chinese_references',None)
        result.pop('chinese_candidates',None)
        result.pop('chinese_supplements',None)
        return result
    extension='chinese_references' not in reference and 'chinese_references' in candidate
    candidate_extension='chinese_candidates' not in reference and 'chinese_candidates' in candidate
    supplement_extension='chinese_supplements' not in reference and 'chinese_supplements' in candidate
    correction_extension='chinese_corrections' in candidate or 'chinese_corrections' in reference
    matching_extension='chinese_matching' in candidate or 'chinese_matching' in reference
    paging_extension='paging_verification' in candidate or 'paging_verification' in reference
    japanese_extension='japanese_verification' in candidate or 'japanese_verification' in reference
    learning_extension='japanese_learning_verification' in candidate or 'japanese_learning_verification' in reference
    pitch_extension='pitch_accent_verification' in candidate or 'pitch_accent_verification' in reference
    left,right=(core(reference),core(candidate)) if extension or candidate_extension or supplement_extension or correction_extension or matching_extension or paging_extension or japanese_extension or learning_extension or pitch_extension else (reference_comparison,candidate_comparison)
    if supplement_extension:
        for k in ('chinese_references','chinese_candidates'):
            if reference_comparison.get(k)!=candidate_comparison.get(k):raise ValueError('existing Chinese data changed: '+k)
    if candidate_extension and reference_comparison.get('chinese_references')!=candidate_comparison.get('chinese_references'):
        raise ValueError('existing reference glosses changed')
    if correction_extension or matching_extension or paging_extension or japanese_extension or learning_extension or pitch_extension:
        for key in ('chinese_references','chinese_candidates','chinese_supplements'):
            if key in reference_comparison and reference_comparison[key]!=candidate_comparison.get(key):
                raise ValueError('unregistered existing Chinese change: '+key)
        for filename in ('chinese-references.json','chinese-supplements.json'):
            old_path=reference_comparison['public_manifest']['version']+'/'+filename
            new_path=candidate_comparison['public_manifest']['version']+'/'+filename
            if old_path in reference_comparison['public_files'] and not (filename=='chinese-references.json' and candidate_extension):
                if reference_comparison['public_files'][old_path]!=candidate_comparison['public_files'].get(new_path):
                    raise ValueError('unregistered Chinese public bytes changed: '+filename)
    scope='exact rows, schemas and public bytes after independently verified Chinese revisions and candidate-policy changes are reversed; actual evidence retained' if correction_extension or matching_extension else 'existing entry/index bytes and DB fingerprints unchanged; intentional reference extension independently verified' if extension or candidate_extension or supplement_extension else 'exact full public and DB equality'
    if paging_extension:scope+='; additional paging files independently proved against retained legacy rows'
    if japanese_extension:scope+='; Japanese files independently checked against pinned original sources, target pairs and editorial records'
    if learning_extension:scope+='; only the independently proved Japanese learning file and three capability fields excluded, with exact committed text, parent definition/target/pair binding and complete example translations verified'
    if pitch_extension:scope+='; only the two independently reconstructed UniDic accent files and four capability fields excluded; exact pair/restricted POS, verb class, ordered accent types, attribution and complete declared JLPT coverage checked'
    return left,right,scope

def main():
    if len(sys.argv)>1 and sys.argv[1]=='--single':
        _,_,root,source,tomoshi,work,producer,out,matching_policy,frozen_lock,*cache=sys.argv
        if len(cache)>3:raise ValueError('unexpected cache arguments')
        layer=Path(cache[0]) if cache and cache[0]!='-' else None
        export=Path(cache[1]) if len(cache)>1 and cache[1]!='-' else None
        japanese=Path(cache[2]) if len(cache)>2 and cache[2]!='-' else None
        r=single(Path(root),Path(source),Path(tomoshi),Path(work),producer,layer,matching_policy,
                 frozen_lock=Path(frozen_lock),export_cache=export,japanese_sources=japanese)
        Path(out).write_text(json.dumps(r,ensure_ascii=False))
        print('Completed',root,json.dumps(r['phase_seconds']),flush=True)
        return
    p=argparse.ArgumentParser()
    p.add_argument('--baseline',type=Path,required=True);p.add_argument('--candidate',type=Path,required=True)
    p.add_argument('--source',type=Path,required=True);p.add_argument('--tomoshi',type=Path,required=True)
    p.add_argument('--work',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--candidate-producer',required=True);p.add_argument('--baseline-producer',required=True);p.add_argument('--retain-candidate',type=Path)
    p.add_argument('--frozen-lock',type=Path,required=True,help='explicit exact-input/date lock for this historical comparison')
    p.add_argument('--japanese-sources',type=Path);a=p.parse_args()
    if a.japanese_sources is not None:a.japanese_sources=a.japanese_sources.resolve()
    a.frozen_lock=a.frozen_lock.resolve();frozen=verified_sources(a.source,a.frozen_lock)
    a.work.mkdir(parents=True,exist_ok=True)
    for name,expected in [('JMdict_NG.gz',SOURCE_SHA),('JMdict_e_NG_examp.gz',EXAMPLES_SHA)]:
        with (a.source/name).open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=expected:raise ValueError('unexpected frozen source: '+name)
    results={}
    for mode,root,producer in [('baseline',a.baseline,a.baseline_producer),('candidate',a.candidate,a.candidate_producer)]:
        results[mode]=invoke(root.resolve(),a.source.resolve(),a.tomoshi.resolve(),(a.work/mode).resolve(),producer,retain_public=a.retain_candidate if mode=='candidate' else None,matching_policy=LEGACY if mode=='baseline' else CURRENT,frozen_lock=a.frozen_lock,japanese_sources=a.japanese_sources if mode=='candidate' else None)
    reference=results['baseline'].pop('evidence');candidate=results['candidate'].pop('evidence')
    left,right,comparison_scope=comparison_pair(reference,candidate)
    different=[k for k in left.keys()|right.keys() if left.get(k)!=right.get(k)]
    equivalent=not different and results['baseline']['sqlite_source_id']==results['candidate']['sqlite_source_id']
    changes={k:round(100*(results['baseline']['phase_seconds'][k]-results['candidate']['phase_seconds'][k])/results['baseline']['phase_seconds'][k],2)
             for k in results['baseline']['phase_seconds'] if k in results['candidate']['phase_seconds'] and results['baseline']['phase_seconds'][k]>0}
    report={'scope':'one paired full production cold build on the same runner, identical source archives; network and CI deployment excluded; candidate uses actual parallel production entry point',
            'validation_context':{'kind':'historical-regression','created':frozen['created'],'source_lock_sha256':frozen_validation.digest(a.frozen_lock),'sources':frozen['files']},
            'baseline_commit':BASELINE,'source_sha256':SOURCE_SHA,'examples_sha256':EXAMPLES_SHA,
            'python':sys.version,'equivalent':equivalent,'different':different,'runs':results,'reduction_percent':changes,
            'public_file_count':len(reference['public_files']),'candidate_public_file_count':len(candidate['public_files']),'reference_extension':candidate.get('chinese_references'),'candidate_extension':candidate.get('chinese_candidates'),'supplement_extension':candidate.get('chinese_supplements'),'correction_verification':candidate.get('chinese_corrections'),'matching_verification':candidate.get('chinese_matching'),'comparison_scope':comparison_scope,'master':reference['master'],'examples':reference['examples'],
            'chinese_sidecar':reference['chinese_sidecar'],'translation_statuses':reference['translation_statuses'],'note_statuses':reference['note_statuses']}
    report['paging_verification']=candidate.get('paging_verification')
    report['japanese_verification']=candidate.get('japanese_verification')
    report['japanese_learning_verification']=candidate.get('japanese_learning_verification')
    report['pitch_accent_verification']=candidate.get('pitch_accent_verification')
    evidence_file=a.output.with_name(a.output.stem+'-evidence.json')
    evidence_file.write_text(json.dumps({'baseline':reference,'candidate':candidate},ensure_ascii=False,indent=2)+'\n')
    report['actual_and_normalized_evidence']={'file':evidence_file.name,'sha256':hashlib.sha256(evidence_file.read_bytes()).hexdigest()}
    if (a.candidate/'scripts'/'layer_cache.py').is_file() and equivalent:
        layers=(a.work/'layers').resolve()
        scenarios={}
        expected={'seed':{'master':False,'examples':False,'chinese':False},
                  'warm':{'master':True,'examples':True,'chinese':True},
                  'partial':{'master':True,'examples':False,'chinese':True}}
        for scenario in expected:
            if scenario=='partial':shutil.rmtree(layers/'examples')
            r=invoke(a.candidate.resolve(),a.source.resolve(),a.tomoshi.resolve(),(a.work/scenario).resolve(),a.candidate_producer,layers,frozen_lock=a.frozen_lock,japanese_sources=a.japanese_sources)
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
        if (a.candidate/'scripts'/'export_cache.py').is_file():
            cores=(a.work/'export-core').resolve();core_scenarios={};key=None
            expected_digest=evidence_digest(candidate)
            for scenario,hit in (('seed',False),('warm',True),('missing',False),('corrupt',False)):
                if scenario in ('missing','corrupt'):
                    target=next(iter(sorted((cores/key/'entries').glob('*.json'))))
                    if scenario=='missing':target.unlink()
                    else:
                        with target.open('ab') as stream:stream.write(b'\n')
                result=invoke(a.candidate.resolve(),a.source.resolve(),a.tomoshi.resolve(),
                    (a.work/('core-'+scenario)).resolve(),a.candidate_producer,layers,
                    frozen_lock=a.frozen_lock,export_cache=cores,japanese_sources=a.japanese_sources)
                observed=result.pop('evidence')
                if observed!=candidate:
                    raise RuntimeError('export core '+scenario+' output differs: '+str([k for k in candidate.keys()|observed.keys() if candidate.get(k)!=observed.get(k)]))
                if result['export_cache_reuse'] is not hit or result['layer_reuse']!=dict.fromkeys(('master','examples','chinese'),True):
                    raise RuntimeError('unexpected export cache reuse: '+scenario)
                current=result['export_cache_key']
                if not isinstance(current,str) or len(current)!=64 or (key is not None and current!=key):
                    raise RuntimeError('unstable export core identity')
                key=current
                result['actual_evidence_sha256']=evidence_digest(observed)
                result['exact_evidence_matches_uncached']=True
                core_scenarios[scenario]=result
            report['export_cache_scenarios']=core_scenarios
            report['export_cache_expected_evidence_sha256']=expected_digest
            report['export_cache_bytes']=sum(path.stat().st_size for path in (cores/key).rglob('*') if path.is_file())
            report['export_cache_scope']='same verified warm database layers; stable JSON restore uses checked copies; dynamic Chinese output and full seal rerun; cold seed includes verified cache saving; missing and corrupt core files rebuild independently; Actions upload/download excluded'
            report['export_cache_reduction_percent']={name:round(100*(scenarios['warm']['phase_seconds']['cold_build_total']-result['phase_seconds']['cold_build_total'])/scenarios['warm']['phase_seconds']['cold_build_total'],2) for name,result in core_scenarios.items()}
    a.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n')
    print(json.dumps(report,ensure_ascii=False,indent=2))
    if not equivalent:raise RuntimeError('output equivalence failed: '+str(different))

if __name__=='__main__':main()
