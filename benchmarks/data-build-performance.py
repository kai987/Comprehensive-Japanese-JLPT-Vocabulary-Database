"""Paired production cold-build comparison on the same pinned source inputs.
All rows, schemas and public bytes match after independently verified Chinese
revisions and candidate-policy changes are reversed in a comparison copy.
"""
import argparse, hashlib, json, math, re, resource, shutil, sqlite3, statistics, subprocess, sys, time, uuid
from contextlib import closing, contextmanager
from pathlib import Path
from chinese_correction_audit import CorrectionAudit,file_info
from chinese_matching_audit import MatchingAudit,LEGACY,CURRENT
from historical_context import verified_sources,catalog_context,validation as frozen_validation
from paged_catalog_audit import audit as audit_paged_catalog
from build_audit_workers import optional_layer_audits,validate_japanese_profile
import build_pipeline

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

def audit_wall_seconds(result):
    """Sum only disjoint audit wall intervals, never overlapping workers."""
    grouped=set();wall=0.0
    for group in result.get('audit_groups',{}).values():
        names=group['stages']
        if len(set(names))!=len(names) or grouped.intersection(names) or not set(names)<=result['audit_seconds'].keys():
            raise ValueError('overlapping or unknown audit timing group')
        grouped.update(names);wall+=group['wall_seconds']
    wall+=sum(value for name,value in result['audit_seconds'].items() if name not in grouped)
    return round(wall,3)

def single(repo,source,tomoshi,work,producer,layer_cache=None,matching_policy=CURRENT,*,frozen_lock,export_cache=None,japanese_sources=None,audit_workers=2,ready=None):
    audit_seconds={}
    with audit_timing(audit_seconds,'source_verification'):
        frozen=verified_sources(source,frozen_lock)
        if frozen['files']['JMdict_NG.gz']['sha256']!=SOURCE_SHA or frozen['files']['JMdict_e_NG_examp.gz']['sha256']!=EXAMPLES_SHA:
            raise ValueError('benchmark requires its declared frozen source pair')
        if file_info(tomoshi)['sha256']!=TOMOSHI_SHA:raise ValueError('unexpected frozen Tomoshi source')
    sys.path.insert(0,str(repo.resolve()))
    from scripts import public_catalog
    with catalog_context(public_catalog,frozen) as validation_options:
        result=_single(repo,source,tomoshi,work,producer,layer_cache,matching_policy,validation_options,export_cache,japanese_sources,audit_workers,ready=ready)
        result['audit_seconds']={**audit_seconds,**result['audit_seconds']}
        result['audit_wall_seconds']=audit_wall_seconds(result)
        return result

def _single(repo,source,tomoshi,work,producer,layer_cache,matching_policy,validation_options,export_cache=None,japanese_sources=None,audit_workers=2,*,ready=None):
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
        if ready is not None:
            # The producer has sealed public/cache files, finished all database
            # inspection and closed its SQLite handles. Remaining audits read
            # this scenario's private public directory and immutable sources.
            ready.emit(sealed_build_binding(report, producer))
        inventory=json.loads((output/public_catalog.INVENTORY).read_text())
        manifest=report['manifest']
        with audit_timing(audit_seconds,'paged_catalog'):
            paging=audit_paged_catalog(output,manifest,inventory['files'])
        if paging['file_count']:evidence['paging_verification']=paging
        audit_profiles={}
        optional_proofs,optional_seconds,audit_groups=optional_layer_audits(
            output,repo,manifest,inventory['files'],japanese_sources,audit_workers,profiles=audit_profiles)
        evidence.update(optional_proofs);audit_seconds.update(optional_seconds)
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
        return {'phase_seconds':report['phase_seconds'],'audit_seconds':audit_seconds,'audit_groups':audit_groups,'audit_profiles':audit_profiles,'workers':report['workers'],'cache_check_runs_seconds':checks,'layer_reuse':report.get('layer_reuse'),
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

def invoke(root,source,tomoshi,work,producer,layer_cache=None,retain_public=None,matching_policy=CURRENT,*,frozen_lock,export_cache=None,japanese_sources=None,audit_workers=2):
    path=work.with_suffix('.result.json')
    args=[sys.executable,__file__,'--single',str(root),str(source),str(tomoshi),str(work),producer,str(path),matching_policy,str(frozen_lock)]
    args.extend([str(layer_cache) if layer_cache is not None else '-',str(export_cache) if export_cache is not None else '-',str(japanese_sources) if japanese_sources is not None else '-'])
    args.append(str(audit_workers))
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

def sealed_build_binding(report, producer):
    return {'producer': producer, 'export_cache_key': report['export_cache_key'],
            'export_cache_reuse': report['export_cache_reuse'], 'layer_reuse': report['layer_reuse'],
            'public_summary': report['summary'], 'manifest_sha256': evidence_digest(report['manifest'])}


def result_build_binding(result, producer):
    # The owned --single command and all three catalog checks use this exact
    # context producer; no producer claim from an unverified result is accepted.
    return {'producer': producer, 'export_cache_key': result['export_cache_key'],
            'export_cache_reuse': result['export_cache_reuse'], 'layer_reuse': result['layer_reuse'],
            'public_summary': result['public_summary'],
            'manifest_sha256': evidence_digest(result['evidence']['public_manifest'])}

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


SCENARIOS = ('baseline', 'candidate', 'db-seed', 'db-warm', 'db-partial',
             'json-seed', 'json-warm', 'json-missing', 'json-corrupt')
COLD_SCENARIOS = SCENARIOS[:2]
SEED_SCENARIOS = SCENARIOS[:3]
JSON_SCENARIOS = SCENARIOS[5:]
BRANCH_SCENARIOS = {'db-cache': SCENARIOS[3:5], 'json-seed': ('json-seed',),
                    'json-warm': ('json-warm',), 'json-recovery': SCENARIOS[7:]}
STAGE_SCHEMA = 3
AUDIT_KEYS = {
    'source_verification', 'db_master_integrity_fingerprint',
    'db_examples_integrity_fingerprint', 'db_chinese_sidecar_integrity_fingerprint',
    'chinese_correction_inputs', 'chinese_sidecar_corrections', 'chinese_reconstruction',
    'chinese_references_and_candidates', 'chinese_supplements', 'chinese_public_corrections',
    'chinese_candidate_normalization', 'paged_catalog', 'japanese_catalog',
    'japanese_learning', 'pitch_accent', 'catalog_cache_checks',
}
BASELINE_AUDIT_KEYS = AUDIT_KEYS - {
    'chinese_correction_inputs', 'chinese_sidecar_corrections', 'chinese_supplements',
    'chinese_public_corrections', 'japanese_catalog', 'japanese_learning', 'pitch_accent',
}
BENCHMARK_INPUTS = (
    'data-build-performance.py', 'build_audit_workers.py', 'build_pipeline.py', 'chinese_correction_audit.py',
    'chinese_matching_audit.py', 'historical_context.py', 'paged_catalog_audit.py',
    'japanese_catalog_audit.py', 'japanese_learning_audit.py', 'pitch_accent_audit.py',
)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact(left, right):
    return json.dumps(left, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False) == \
           json.dumps(right, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False)


def finite_seconds(value, label, positive=False):
    require(type(value) in (int, float) and math.isfinite(value)
            and (value > 0 if positive else value >= 0), 'invalid timing: ' + label)
    return value


def write_record(path, value):
    path = Path(path)
    require(not path.exists() and not path.is_symlink(), 'result already exists: ' + str(path))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n', encoding='utf-8')


def read_record(path, expected_sha):
    path = Path(path)
    require(isinstance(expected_sha, str) and re.fullmatch('[a-f0-9]{64}', expected_sha),
            'an exact expected result SHA-256 is required')
    require(path.is_file() and not path.is_symlink() and path.stat().st_size <= 256 * 1024 * 1024,
            'missing, symlinked or oversized stage result')
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == expected_sha, 'stage result SHA-256 mismatch')
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, 'duplicate result JSON key')
            result[key] = value
        return result
    def number(text):
        value = float(text)
        require(math.isfinite(value), 'non-finite result JSON number')
        return value
    return json.loads(raw, object_pairs_hook=unique, parse_float=number,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError('non-finite result JSON number')))


def code_identity(repo):
    repo = Path(repo)
    files = set()
    for pattern in ('requirements*.txt', 'requirements*.lock', 'pyproject.toml', 'uv.lock', 'poetry.lock'):
        files.update(repo.glob(pattern))
    files.update(path for path in (repo / 'scripts').rglob('*')
                 if path.is_file() and '__pycache__' not in path.parts and path.suffix not in ('.pyc', '.pyo'))
    require(files and all(path.is_file() and not path.is_symlink() for path in files),
            'invalid producer input files')
    producer_inputs = {path.relative_to(repo).as_posix(): file_info(path) for path in sorted(files)}
    benchmark_root = Path(__file__).resolve().parent
    return {'producer_inputs_sha256': evidence_digest(producer_inputs),
            'benchmarks': {name: file_info(benchmark_root / name) for name in BENCHMARK_INPUTS},
            'ci_helpers': {'cache_snapshot.py': file_info(benchmark_root.parent / 'ci/cache_snapshot.py')},
            'frozen_lock': file_info(repo / 'ci/frozen-source-pair.json')}


def runtime_identity():
    with closing(sqlite3.connect(':memory:')) as db:
        engine = db.execute('SELECT sqlite_source_id()').fetchone()[0]
    return {'python': sys.version, 'sqlite_source_id': engine}


def input_context(args, baseline_producer=None, *, include_baseline=True):
    frozen = verified_sources(args.source, args.frozen_lock)
    require(frozen['files']['JMdict_NG.gz']['sha256'] == SOURCE_SHA
            and frozen['files']['JMdict_e_NG_examp.gz']['sha256'] == EXAMPLES_SHA,
            'benchmark requires its declared frozen source pair')
    require(file_info(args.tomoshi)['sha256'] == TOMOSHI_SHA, 'unexpected frozen Tomoshi source')
    require(file_info(args.frozen_lock) == file_info(args.candidate / 'ci/frozen-source-pair.json'),
            'source lock differs from candidate checkout')
    context = {'execution_id': args.execution_id, 'candidate_producer': args.candidate_producer,
               'baseline_commit': BASELINE, 'created': frozen['created'], 'sources': frozen['files'],
               'tomoshi_sha256': TOMOSHI_SHA, 'code': code_identity(args.candidate),
               'runtime': runtime_identity(), 'audit_workers': args.audit_workers}
    if include_baseline:
        context['baseline_producer'] = baseline_producer or args.baseline_producer
    return context


def validate_context(args, context, *, verify_inputs, include_baseline=True):
    fields = {'execution_id', 'candidate_producer', 'baseline_commit', 'created', 'sources',
              'tomoshi_sha256', 'code', 'runtime', 'audit_workers'}
    if include_baseline:
        fields.add('baseline_producer')
    require(isinstance(context, dict) and set(context) == fields, 'unknown execution context fields')
    require(context['baseline_commit'] == BASELINE and context['tomoshi_sha256'] == TOMOSHI_SHA,
            'fixed historical baseline or Chinese source changed')
    lock = frozen_validation.load_lock(args.candidate / 'ci/frozen-source-pair.json', 'source-pair')
    require(context['created'] == lock['created'] and exact(context['sources'], lock['files'])
            and context['sources']['JMdict_NG.gz']['sha256'] == SOURCE_SHA
            and context['sources']['JMdict_e_NG_examp.gz']['sha256'] == EXAMPLES_SHA,
            'reference frozen source binding changed')
    require(isinstance(context['runtime'], dict)
            and set(context['runtime']) == {'python', 'sqlite_source_id'}
            and all(isinstance(value, str) and value for value in context['runtime'].values()),
            'invalid reference runtime identity')
    for key in ('candidate_producer', 'baseline_producer') if include_baseline else ('candidate_producer',):
        require(isinstance(context[key], str) and re.fullmatch('[a-f0-9]{64}', context[key]),
                'invalid reference producer identity')
        requested = getattr(args, key, None)
        require(requested is None or requested == context[key], 'requested producer differs from reference')
    require(context['execution_id'] == args.execution_id, 'reference belongs to another execution')
    require(exact(context['code'], code_identity(args.candidate)), 'reference code/producer inputs differ from checkout')
    require(type(context['audit_workers']) is int and context['audit_workers'] == args.audit_workers,
            'audit worker configuration changed')
    if verify_inputs:
        expected = input_context(args, context.get('baseline_producer'), include_baseline=include_baseline)
        require(exact(context, expected), 'branch source/runtime/producer identity differs')


def snapshot_tools():
    # Import only in the coordinator. --single must not preload the candidate's
    # scripts package before selecting the historical baseline producer.
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from ci import cache_snapshot
    return cache_snapshot


def read_stage(path, expected_sha, kind, names, extra_fields=()):
    result = read_record(path, expected_sha)
    require(isinstance(result, dict)
            and set(result) == {'schema', 'kind', 'context', 'runs', *extra_fields}
            and type(result['schema']) is int and result['schema'] == STAGE_SCHEMA
            and result['kind'] == kind, 'invalid stage schema: ' + kind)
    require(isinstance(result['runs'], dict) and set(result['runs']) == set(names),
            'incomplete or duplicate stage scenarios: ' + kind)
    return result


def cache_inventory(root):
    root = Path(root)
    require(root.is_dir() and not root.is_symlink(), 'missing regular DB cache snapshot')
    require({path.name for path in root.iterdir()} == {'master', 'examples', 'chinese'},
            'complete three-layer cache snapshot required')
    files = {}
    for kind in ('master', 'examples', 'chinese'):
        folder = root / kind
        require(folder.is_dir() and not folder.is_symlink(), 'invalid DB cache layer directory')
        versions = list(folder.iterdir())
        require(len(versions) == 1 and re.fullmatch('[a-f0-9]{64}', versions[0].name),
                'one exact identity per DB layer required')
        version = versions[0]
        require(version.is_dir() and not version.is_symlink(), 'invalid DB cache identity directory')
        require({path.name for path in version.iterdir()} == {'database.sqlite', 'layer.json'},
                'unexpected DB cache snapshot members')
        for name, limit in (('database.sqlite', 1536 * 1024 * 1024), ('layer.json', 1024 * 1024)):
            path = version / name
            require(path.is_file() and not path.is_symlink() and path.stat().st_size <= limit,
                    'invalid DB cache snapshot file')
            files[path.relative_to(root).as_posix()] = file_info(path)
    return files


def verify_cache_description(files):
    require(isinstance(files, dict) and len(files) == 6, 'exact six-file DB snapshot inventory required')
    identities = {}
    for name, proof in files.items():
        match = re.fullmatch(r'(master|examples|chinese)/([a-f0-9]{64})/(database\.sqlite|layer\.json)', name)
        require(match is not None, 'invalid DB snapshot inventory path')
        kind, key, filename = match.groups()
        identities.setdefault(kind, set()).add(key)
        limit = 1536 * 1024 * 1024 if filename == 'database.sqlite' else 1024 * 1024
        require(isinstance(proof, dict) and set(proof) == {'bytes', 'sha256'}
                and type(proof['bytes']) is int and 0 < proof['bytes'] <= limit
                and isinstance(proof['sha256'], str) and re.fullmatch('[a-f0-9]{64}', proof['sha256']),
                'invalid DB snapshot file proof')
    require(set(identities) == {'master', 'examples', 'chinese'}
            and all(len(keys) == 1 for keys in identities.values()), 'invalid complete DB snapshot identities')


def clone_cache(source, destination, expected):
    source, destination = Path(source), Path(destination)
    require(not destination.exists() and not destination.is_symlink(), 'branch cache must start in a new directory')
    require(not destination.resolve().is_relative_to(source.resolve())
            and not source.resolve().is_relative_to(destination.resolve()), 'cache copy directories overlap')
    require(exact(cache_inventory(source), expected), 'reference DB cache snapshot checksum mismatch')
    # copytree creates independent writable inodes. Never hardlink corruption
    # tests or let one branch delete another branch's examples cache.
    shutil.copytree(source, destination, copy_function=shutil.copy2)
    require(exact(cache_inventory(destination), expected), 'copied DB cache snapshot checksum mismatch')


def no_evidence_timings(value):
    if isinstance(value, dict):
        require(not ({'phase_seconds', 'audit_seconds', 'audit_groups', 'audit_wall_seconds',
                      'audit_profiles', 'phases_seconds', 'total_seconds',
                      'subprocess_wall_seconds', 'cache_check_runs_seconds', 'scenario_pipeline'} & value.keys()),
                'timings leaked into deterministic evidence')
        for child in value.values():
            no_evidence_timings(child)
    elif isinstance(value, list):
        for child in value:
            no_evidence_timings(child)


PIPELINE_PAIRS = (('db-warm', 'db-partial'), ('json-missing', 'json-corrupt'))


def verify_pipeline_diagnostic(name, diagnostic, wall):
    pair = next((pair for pair in PIPELINE_PAIRS if name in pair), None)
    require(pair is not None, 'unexpected overlapped scenario: ' + name)
    require(isinstance(diagnostic, dict)
            and set(diagnostic) == {'schema', 'mode', 'pair_wall_seconds', 'scenarios'}
            and type(diagnostic['schema']) is int and diagnostic['schema'] == 1
            and diagnostic['mode'] == 'post-build-audit-overlap', 'invalid pipeline diagnostic')
    total = finite_seconds(diagnostic['pair_wall_seconds'], 'pipeline/pair-wall', True)
    rows = diagnostic['scenarios']
    require(isinstance(rows, dict) and set(rows) == set(pair), 'pipeline scenario scope differs')
    for scenario, row in rows.items():
        require(isinstance(row, dict)
                and set(row) == {'pid', 'started_seconds', 'ready_seconds', 'completed_seconds'}
                and type(row['pid']) is int and row['pid'] > 0, 'invalid pipeline process diagnostic')
        for field in ('started_seconds', 'ready_seconds', 'completed_seconds'):
            finite_seconds(row[field], 'pipeline/' + scenario + '/' + field)
        require(row['started_seconds'] <= row['ready_seconds'] <= row['completed_seconds'] <= total,
                'invalid pipeline event order')
    require(rows[pair[0]]['ready_seconds'] <= rows[pair[1]]['started_seconds'],
            'next scenario started before the previous sealed build')
    require(abs(rows[name]['completed_seconds'] - rows[name]['started_seconds'] - wall) <= 0.001,
            'pipeline scenario wall differs from subprocess wall')


def verify_pipeline_records(records):
    for pair in PIPELINE_PAIRS:
        present = [name for name in pair if name in records and 'scenario_pipeline' in records[name]]
        if present:
            require(len(present) == 2, 'pipeline diagnostic missing from its paired result')
            require(exact(records[pair[0]]['scenario_pipeline'], records[pair[1]]['scenario_pipeline']),
                    'paired pipeline diagnostics differ')


def verify_result(name, result, candidate, context, *, compare_candidate=True):
    require(isinstance(result, dict), 'missing build result: ' + name)
    require(compare_candidate or (name in ('db-seed', 'json-seed') and candidate is None),
            'only pending DB/JSON seeds may await a cold comparison')
    evidence = result['evidence']
    no_evidence_timings(evidence)
    require(result['sqlite_source_id'] == context['runtime']['sqlite_source_id'], 'SQLite runtime changed: ' + name)
    require(result['workers'] == 2, 'production worker count changed: ' + name)
    for stage, seconds in result['phase_seconds'].items():
        finite_seconds(seconds, name + '/' + stage)
    cold = finite_seconds(result['phase_seconds']['cold_build_total'], name + '/cold', True)
    wall = finite_seconds(result['subprocess_wall_seconds'], name + '/wall', True)
    if 'scenario_pipeline' in result:
        verify_pipeline_diagnostic(name, result['scenario_pipeline'], wall)
    expected_stages = BASELINE_AUDIT_KEYS if name == 'baseline' else AUDIT_KEYS
    require(set(result['audit_seconds']) == expected_stages, 'incomplete independent audit stages: ' + name)
    for stage, seconds in result['audit_seconds'].items():
        finite_seconds(seconds, name + '/' + stage)
    profiles = result.get('audit_profiles', {})
    require(isinstance(profiles, dict)
            and set(profiles) == (set() if name == 'baseline' else {'japanese_catalog'}),
            'independent audit profile scope changed: ' + name)
    if profiles:
        validate_japanese_profile(profiles['japanese_catalog'], result['audit_seconds']['japanese_catalog'],
                                  evidence['japanese_verification'], evidence['public_files'],
                                  evidence['public_manifest']['version'])
    groups = result.get('audit_groups', {})
    require(set(groups) == (set() if name == 'baseline' else {'optional_layers'}), 'audit group scope changed: ' + name)
    if groups:
        group = groups['optional_layers']
        require(set(group) == {'stages', 'workers', 'wall_seconds'}
                and group['stages'] == ['japanese_catalog', 'japanese_learning', 'pitch_accent']
                and type(group['workers']) is int and group['workers'] == context['audit_workers'],
                'invalid optional-layer audit group: ' + name)
        finite_seconds(group['wall_seconds'], name + '/optional-layers')
    audit_wall = finite_seconds(result['audit_wall_seconds'], name + '/audit-wall')
    require(audit_wall == audit_wall_seconds(result), 'audit wall subtotal differs: ' + name)
    require(cold + audit_wall <= wall + 0.25, 'overlapping build/audit wall intervals: ' + name)
    checks = result['cache_check_runs_seconds']
    require(isinstance(checks, list) and len(checks) == 3, 'three complete catalog checks required: ' + name)
    for value in checks:
        finite_seconds(value, name + '/cache-check')
    manifest, files = evidence['public_manifest'], evidence['public_files']
    require(manifest['entries'] == ENTRIES, 'full-source entry count differs: ' + name)
    summary = {**{key: manifest[key] for key in ('created', 'snapshot', 'entries', 'version')},
               'files': len(files), 'bytes': sum(proof['bytes'] for proof in files.values())}
    require(exact(result['public_summary'], summary), 'build summary differs from complete evidence: ' + name)
    if name != 'baseline':
        if compare_candidate:
            require(candidate is not None and exact(evidence, candidate), 'complete candidate evidence differs: ' + name)
        require(all(key in evidence for key in ('paging_verification', 'japanese_verification',
                                                'japanese_learning_verification', 'pitch_accent_verification')),
                'complete optional-layer proofs required: ' + name)
    if name in ('candidate', 'db-seed'):
        expected_reuse = dict.fromkeys(('master', 'examples', 'chinese'), False)
    elif name == 'db-partial':
        expected_reuse = {'master': True, 'examples': False, 'chinese': True}
    elif name != 'baseline':
        expected_reuse = dict.fromkeys(('master', 'examples', 'chinese'), True)
    else:
        expected_reuse = result['layer_reuse']
    require(exact(result['layer_reuse'], expected_reuse), 'unexpected DB cache reuse: ' + name)
    if name.startswith('json-'):
        require(result['export_cache_reuse'] is (name == 'json-warm'), 'unexpected JSON cache reuse: ' + name)
        require(isinstance(result['export_cache_key'], str) and re.fullmatch('[a-f0-9]{64}', result['export_cache_key']),
                'invalid JSON cache identity: ' + name)
        require(result['actual_evidence_sha256'] == evidence_digest(evidence),
                'JSON cache proof digest differs: ' + name)
        if compare_candidate:
            require(result['exact_evidence_matches_uncached'] is True,
                    'JSON cache proof binding differs: ' + name)
        else:
            require(result['exact_evidence_matches_uncached'] is None,
                    'pending JSON seed cannot claim an uncached comparison')


def verify_pair(records, context):
    candidate = records['candidate']['evidence']
    for name in ('baseline', 'candidate'):
        verify_result(name, records[name], candidate, context)
    left, right, scope = comparison_pair(records['baseline']['evidence'], candidate)
    require(exact(left, right), 'complete baseline/candidate equivalence failed')
    return candidate, scope


def run_build(args, name, root, producer, *, layers=None, cores=None, retained=None, matching=CURRENT, japanese=True):
    return invoke(root.resolve(), args.source.resolve(), args.tomoshi.resolve(), (args.work / name).resolve(),
                  producer, layer_cache=layers, retain_public=retained, matching_policy=matching,
                  frozen_lock=args.frozen_lock, export_cache=cores,
                  japanese_sources=args.japanese_sources if japanese else None, audit_workers=args.audit_workers)


def paired_builds(args, context):
    records = {}
    records['baseline'] = run_build(args, 'baseline', args.baseline, args.baseline_producer,
                                    matching=LEGACY, japanese=False)
    records['candidate'] = run_build(args, 'candidate', args.candidate, args.candidate_producer,
                                     retained=args.retain_candidate)
    verify_pair(records, context)
    return records


def overlapped_builds(args, names, layers, candidate, context, prepare, *, cores=None, expected_key=None):
    require(tuple(names) in PIPELINE_PAIRS, 'only complete cache recovery pairs may overlap')
    require(type(args.audit_workers) is int and args.audit_workers in (1, 2),
            'overlapped audit worker budget exceeded')
    manifest, files = candidate['public_manifest'], candidate['public_files']
    summary = {**{key: manifest[key] for key in ('created', 'snapshot', 'entries', 'version')},
               'files': len(files), 'bytes': sum(proof['bytes'] for proof in files.values())}
    specs = []
    for name in names:
        work = (args.work / name).resolve()
        path = work.with_suffix('.result.json')
        command = [sys.executable, __file__, '--single', str(args.candidate.resolve()),
                   str(args.source.resolve()), str(args.tomoshi.resolve()), str(work),
                   args.candidate_producer, str(path), CURRENT, str(args.frozen_lock),
                   str(layers), str(cores) if cores is not None else '-',
                   str(args.japanese_sources), str(args.audit_workers)]
        specs.append(build_pipeline.BuildProcess(name, command, path, work))

    def verify_ready(name, ready):
        reuse = dict.fromkeys(('master', 'examples', 'chinese'), True)
        if name == 'db-partial':
            reuse['examples'] = False
        expected = {'producer': context['candidate_producer'],
                    'export_cache_key': expected_key, 'export_cache_reuse': False,
                    'layer_reuse': reuse, 'public_summary': summary,
                    'manifest_sha256': evidence_digest(manifest)}
        require(exact(ready, expected), 'sealed build readiness differs from its reference: ' + name)

    def accept(name, result, ready):
        require(exact(result_build_binding(result, context['candidate_producer']), ready),
                'final result differs from sealed readiness: ' + name)
        if name.startswith('json-'):
            result['actual_evidence_sha256'] = evidence_digest(result['evidence'])
            result['exact_evidence_matches_uncached'] = exact(result['evidence'], candidate)
        verify_result(name, result, candidate, context)
        return result

    records, diagnostic = build_pipeline.run_pair(specs, prepare=prepare,
                                                 verify_ready=verify_ready, accept=accept)
    for name, result in records.items():
        result['scenario_pipeline'] = diagnostic
        verify_result(name, result, candidate, context)
    verify_pipeline_records(records)
    # Both processes, including all audit workers, are complete before either
    # private public directory can be removed.
    for spec in specs:
        shutil.rmtree(spec.work)
    return records


def db_builds(args, layers, candidate, context, names, *, overlap=False):
    names = tuple(names)
    require(type(overlap) is bool, 'invalid overlap flag')
    if overlap:
        require(names == PIPELINE_PAIRS[0], 'only DB warm/partial may overlap')
        def prepare(name):
            if name == 'db-partial':
                shutil.rmtree(layers / 'examples')
        return overlapped_builds(args, names, layers, candidate, context, prepare)
    records = {}
    for name in names:
        if name == 'db-partial':
            shutil.rmtree(layers / 'examples')
        result = run_build(args, name, args.candidate, args.candidate_producer, layers=layers)
        verify_result(name, result, candidate, context)
        records[name] = result
    return records


def json_builds(args, layers, candidate, context, names=JSON_SCENARIOS, *, cores=None, expected_key=None,
                pending=False, overlap=False):
    names = tuple(names)
    require(names in (JSON_SCENARIOS, BRANCH_SCENARIOS['json-seed'],
                      BRANCH_SCENARIOS['json-warm'], BRANCH_SCENARIOS['json-recovery']),
            'invalid JSON cache scenario order')
    require(type(pending) is bool and (not pending or
            (names == BRANCH_SCENARIOS['json-seed'] and candidate is None)),
            'only an isolated JSON seed may have a pending comparison')
    cores = Path(cores) if cores is not None else (args.work / 'export-core').resolve()
    if names[0] == 'json-seed':
        require(expected_key is None and not cores.exists() and not cores.is_symlink(),
                'JSON seed must start with an empty export cache')
    else:
        require(isinstance(expected_key, str) and re.fullmatch('[a-f0-9]{64}', expected_key)
                and cores.is_dir() and not cores.is_symlink(), 'verified JSON seed copy required')
    require(type(overlap) is bool and (not overlap or names == PIPELINE_PAIRS[1]),
            'only JSON missing/corrupt may overlap')
    records, key = {}, expected_key
    def prepare(name):
        if name in ('json-missing', 'json-corrupt'):
            choices = sorted((cores / key / 'entries').glob('*.json'))
            require(choices and choices[0].is_file() and not choices[0].is_symlink(), 'missing regular JSON fault-injection target')
            if name == 'json-missing':
                choices[0].unlink()
            else:
                with choices[0].open('ab') as stream:
                    stream.write(b'\n')
    if overlap:
        records = overlapped_builds(args, names, layers, candidate, context, prepare,
                                    cores=cores, expected_key=key)
        size = sum(path.stat().st_size for path in (cores / key).rglob('*') if path.is_file())
        return records, size
    for name in names:
        prepare(name)
        result = run_build(args, name, args.candidate, args.candidate_producer, layers=layers, cores=cores)
        result['actual_evidence_sha256'] = evidence_digest(result['evidence'])
        result['exact_evidence_matches_uncached'] = None if pending else exact(result['evidence'], candidate)
        verify_result(name, result, candidate, context, compare_candidate=not pending)
        current = result['export_cache_key']
        require(key is None or key == current, 'unstable JSON export cache identity')
        key = current
        records[name] = result
    size = sum(path.stat().st_size for path in (cores / key).rglob('*') if path.is_file())
    return records, size


def load_reference(args, *, verify_inputs):
    reference = read_record(args.state_dir / 'reference.json', args.state_sha256)
    require(isinstance(reference, dict)
            and set(reference) == {'schema', 'kind', 'context', 'runs', 'cache_files', 'stage_inputs'}
            and type(reference['schema']) is int and reference['schema'] == STAGE_SCHEMA
            and reference['kind'] == 'full-source-seed', 'invalid seed reference schema')
    context = reference['context']
    validate_context(args, context, verify_inputs=verify_inputs)
    require(isinstance(reference['stage_inputs'], dict)
            and set(reference['stage_inputs']) == {'cold', 'db-seed'}
            and all(isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)
                    for value in reference['stage_inputs'].values()), 'invalid seed input digest binding')
    require(isinstance(reference['runs'], dict) and set(reference['runs']) == set(SEED_SCENARIOS),
            'seed must contain exactly baseline, cold and DB seed')
    verify_cache_description(reference['cache_files'])
    candidate, _ = verify_pair(reference['runs'], context)
    verify_result('db-seed', reference['runs']['db-seed'], candidate, context)
    return reference


def stage_cold(args):
    context = input_context(args)
    records = paired_builds(args, context)
    result = {'schema': STAGE_SCHEMA, 'kind': 'cold-pair', 'context': context, 'runs': records}
    write_record(args.output, result)
    print(json.dumps({'stage': 'cold', 'scenarios': list(records), 'result': file_info(args.output)}), flush=True)


def stage_db_seed(args):
    require(not args.state_dir.exists() and not args.state_dir.is_symlink(), 'seed state directory must be new')
    args.state_dir.mkdir(parents=True)
    context = input_context(args, include_baseline=False)
    layers = (args.state_dir / 'layers').resolve()
    result = run_build(args, 'db-seed', args.candidate, args.candidate_producer, layers=layers)
    # A fresh DB seed has no authoritative cold proof yet. Validate its actual
    # audit/result structure here; only stage_seed may declare equivalence.
    verify_result('db-seed', result, None, context, compare_candidate=False)
    pending = {'schema': STAGE_SCHEMA, 'kind': 'db-seed-pending', 'context': context,
               'runs': {'db-seed': result}, 'cache_files': cache_inventory(layers)}
    verify_cache_description(pending['cache_files'])
    write_record(args.output, pending)
    print(json.dumps({'stage': 'db-seed', 'comparison': 'pending-cold-reference',
                      'result': file_info(args.output)}), flush=True)


def load_db_seed(args, *, verify_inputs):
    """Authenticate a pending DB seed without granting comparison authority."""
    pending = read_stage(args.db_seed_result, args.db_seed_result_sha256, 'db-seed-pending',
                         ('db-seed',), ('cache_files',))
    validate_context(args, pending['context'], verify_inputs=verify_inputs, include_baseline=False)
    verify_result('db-seed', pending['runs']['db-seed'], None, pending['context'], compare_candidate=False)
    verify_cache_description(pending['cache_files'])
    return pending


def stage_seed(args):
    require(not args.state_dir.exists() and not args.state_dir.is_symlink(), 'seed reference directory must be new')
    cold = read_stage(args.cold_result, args.cold_result_sha256, 'cold-pair', COLD_SCENARIOS)
    pending = load_db_seed(args, verify_inputs=False)
    validate_context(args, cold['context'], verify_inputs=False)
    candidate_context = {key: value for key, value in cold['context'].items() if key != 'baseline_producer'}
    require(exact(pending['context'], candidate_context),
            'DB seed belongs to another execution, producer, source, code or runtime')
    candidate, _ = verify_pair(cold['runs'], cold['context'])
    verify_result('db-seed', pending['runs']['db-seed'], candidate, cold['context'])
    verify_cache_description(pending['cache_files'])
    records = {**cold['runs'], **pending['runs']}
    reference = {'schema': STAGE_SCHEMA, 'kind': 'full-source-seed', 'context': cold['context'],
                 'runs': records, 'cache_files': pending['cache_files'],
                 'stage_inputs': {'cold': args.cold_result_sha256, 'db-seed': args.db_seed_result_sha256}}
    write_record(args.state_dir / 'reference.json', reference)
    print(json.dumps({'stage': 'seed', 'scenarios': list(records),
                      'reference': file_info(args.state_dir / 'reference.json')}), flush=True)


def branch_layers(args, reference):
    layers = (args.work / 'layers').resolve()
    clone_cache(args.db_state_dir / 'layers', layers, reference['cache_files'])
    return layers


def stage_db_cache(args):
    reference = load_reference(args, verify_inputs=True)
    layers = branch_layers(args, reference)
    candidate, context = reference['runs']['candidate']['evidence'], reference['context']
    records = db_builds(args, layers, candidate, context, BRANCH_SCENARIOS['db-cache'],
                        overlap=getattr(args, 'overlap_cache_audits', False))
    verify_pipeline_records(records)
    cache_bytes = {kind: sum(path.stat().st_size for path in (layers / kind).rglob('*') if path.is_file())
                   for kind in ('master', 'examples', 'chinese')}
    result = {'schema': STAGE_SCHEMA, 'kind': 'db-cache', 'context': context, 'reference_sha256': args.state_sha256,
              'runs': records, 'cache_bytes': cache_bytes}
    write_record(args.output, result)
    print(json.dumps({'stage': 'db-cache', 'scenarios': list(records), 'result': file_info(args.output)}), flush=True)


def stage_json_seed(args):
    require(not args.json_state_dir.exists() and not args.json_state_dir.is_symlink(),
            'JSON seed snapshot directory must be new')
    # This work can overlap the cold pair. Its parent is a verified DB-cache
    # description, not an authoritative cold candidate or successful comparison.
    pending = load_db_seed(args, verify_inputs=True)
    layers = branch_layers(args, pending)
    context = pending['context']
    args.json_state_dir.mkdir(parents=True)
    cores = args.json_state_dir / 'export-core'
    records, cache_bytes = json_builds(args, layers, None, context, BRANCH_SCENARIOS['json-seed'],
                                     cores=cores, pending=True)
    key = records['json-seed']['export_cache_key']
    snapshot = snapshot_tools().describe(cores, key, execution_id=args.execution_id,
                                         db_seed_sha256=args.db_seed_result_sha256)
    require(cache_bytes == sum(proof['bytes'] for proof in snapshot['files'].values()), 'JSON snapshot size differs')
    snapshot_path = args.json_state_dir / 'snapshot.json'
    write_record(snapshot_path, snapshot)
    result = {'schema': STAGE_SCHEMA, 'kind': 'json-seed-pending', 'context': context,
              'db_seed_sha256': args.db_seed_result_sha256, 'runs': records, 'cache_bytes': cache_bytes,
              'snapshot_sha256': file_info(snapshot_path)['sha256']}
    write_record(args.output, result)
    print(json.dumps({'stage': 'json-seed', 'comparison': 'pending-cold-reference',
                      'scenarios': list(records), 'result': file_info(args.output),
                      'snapshot': file_info(snapshot_path)}), flush=True)


def load_json_seed(args, reference):
    seed = read_stage(args.json_seed_result, args.json_seed_result_sha256, 'json-seed-pending', ('json-seed',),
                      ('db_seed_sha256', 'cache_bytes', 'snapshot_sha256'))
    validate_context(args, seed['context'], verify_inputs=False, include_baseline=False)
    candidate_context = {key: value for key, value in reference['context'].items() if key != 'baseline_producer'}
    require(seed['db_seed_sha256'] == reference['stage_inputs']['db-seed']
            and exact(seed['context'], candidate_context),
            'JSON seed belongs to another DB parent, execution, source, code or runtime')
    require(seed['snapshot_sha256'] == args.json_snapshot_sha256, 'JSON snapshot digest differs from seed binding')
    snapshot = read_record(args.json_snapshot, args.json_snapshot_sha256)
    snapshot_tools().validate_description(snapshot, execution_id=args.execution_id,
                                          db_seed_sha256=seed['db_seed_sha256'])
    require(type(seed['cache_bytes']) is int and seed['cache_bytes'] > 0
            and seed['cache_bytes'] == sum(proof['bytes'] for proof in snapshot['files'].values()),
            'JSON snapshot measured size differs')
    require(snapshot['core']['summary']['entries'] == ENTRIES
            and snapshot['key'] == seed['runs']['json-seed']['export_cache_key'],
            'JSON snapshot identity or full-source scope differs')
    pending = seed['runs']['json-seed']
    verify_result('json-seed', pending, None, seed['context'], compare_candidate=False)
    # Only this independent cold reference may establish equivalence. Preserve
    # the SHA-bound pending file unchanged; expose a successful summary in memory
    # after the complete comparison, and recheck it again during final assembly.
    candidate = reference['runs']['candidate']['evidence']
    require(exact(pending['evidence'], candidate), 'complete candidate evidence differs: json-seed')
    accepted = {**pending, 'exact_evidence_matches_uncached': True}
    verify_result('json-seed', accepted, candidate, reference['context'])
    print(json.dumps({'stage': 'json-seed-acceptance', 'comparison': 'exact-cold-reference',
                      'db_seed_sha256': seed['db_seed_sha256'],
                      'json_seed_sha256': args.json_seed_result_sha256,
                      'reference_sha256': args.state_sha256,
                      'evidence_sha256': accepted['actual_evidence_sha256']}), flush=True)
    return {**seed, 'runs': {'json-seed': accepted}}, snapshot


def stage_json_branch(args):
    reference = load_reference(args, verify_inputs=True)
    seed, snapshot = load_json_seed(args, reference)
    layers = branch_layers(args, reference)
    cores = args.work / 'export-core'
    snapshot_tools().clone(args.json_state_dir / 'export-core', cores, snapshot,
                           execution_id=args.execution_id, db_seed_sha256=seed['db_seed_sha256'])
    candidate, context = reference['runs']['candidate']['evidence'], reference['context']
    records, cache_bytes = json_builds(args, layers, candidate, context, BRANCH_SCENARIOS[args.stage],
                                      cores=cores, expected_key=snapshot['key'],
                                      overlap=getattr(args, 'overlap_cache_audits', False))
    verify_pipeline_records(records)
    require(cache_bytes == seed['cache_bytes'], 'recovered JSON cache size differs from seed')
    result = {'schema': STAGE_SCHEMA, 'kind': args.stage, 'context': context,
              'reference_sha256': args.state_sha256, 'runs': records, 'cache_bytes': cache_bytes,
              'json_seed_sha256': args.json_seed_result_sha256, 'snapshot_sha256': args.json_snapshot_sha256}
    write_record(args.output, result)
    print(json.dumps({'stage': args.stage, 'scenarios': list(records), 'result': file_info(args.output)}), flush=True)


def complete_report(args, context, records, *, distributed, layer_bytes, export_bytes, stage_inputs=None):
    require(set(records) == set(SCENARIOS), 'exactly nine complete build scenarios are required')
    verify_pipeline_records(records)
    candidate, comparison_scope = verify_pair(records, context)
    for name in SCENARIOS[2:]:
        verify_result(name, records[name], candidate, context)
    require(len({records[name]['export_cache_key'] for name in JSON_SCENARIOS}) == 1,
            'JSON cache identity differs across scenarios')
    require(isinstance(layer_bytes, dict) and set(layer_bytes) == {'master', 'examples', 'chinese'}
            and all(type(value) is int and value > 0 for value in layer_bytes.values())
            and type(export_bytes) is int and export_bytes > 0, 'invalid measured cache sizes')
    reference = records['baseline']['evidence']
    summaries = {name: {key: value for key, value in records[name].items() if key != 'evidence'} for name in SCENARIOS}
    before, after = summaries['baseline']['phase_seconds'], summaries['candidate']['phase_seconds']
    changes = {key: round(100 * (before[key] - after[key]) / before[key], 2)
               for key in before if key in after and before[key] > 0}
    report = {
        'scope': 'one paired full production cold build on the same runner, identical source archives; network and CI deployment excluded; candidate uses actual parallel production entry point',
        'validation_context': {'kind': 'historical-regression', 'created': context['created'],
                               'source_lock_sha256': context['code']['frozen_lock']['sha256'], 'sources': context['sources']},
        'baseline_commit': BASELINE, 'source_sha256': SOURCE_SHA, 'examples_sha256': EXAMPLES_SHA,
        'python': context['runtime']['python'], 'equivalent': True, 'different': [],
        'runs': {name: summaries[name] for name in ('baseline', 'candidate')}, 'reduction_percent': changes,
        'public_file_count': len(reference['public_files']), 'candidate_public_file_count': len(candidate['public_files']),
        'reference_extension': candidate.get('chinese_references'), 'candidate_extension': candidate.get('chinese_candidates'),
        'supplement_extension': candidate.get('chinese_supplements'), 'correction_verification': candidate.get('chinese_corrections'),
        'matching_verification': candidate.get('chinese_matching'), 'comparison_scope': comparison_scope,
        'master': reference['master'], 'examples': reference['examples'], 'chinese_sidecar': reference['chinese_sidecar'],
        'translation_statuses': reference['translation_statuses'], 'note_statuses': reference['note_statuses'],
        'layer_cache_scenarios': {name.removeprefix('db-'): summaries[name] for name in SCENARIOS[2:5]},
        'layer_cache_bytes': layer_bytes,
        'export_cache_scenarios': {name.removeprefix('json-'): summaries[name] for name in SCENARIOS[5:]},
        'export_cache_expected_evidence_sha256': evidence_digest(candidate), 'export_cache_bytes': export_bytes,
        'execution': {'id': context['execution_id'], 'topology': 'early-json-seed' if distributed else 'same-runner-sequential',
                      'builds': 9, 'candidate_independent_audits': 8, 'audit_workers': context['audit_workers'],
                      'same_runner_cold_pair': True, 'cache_speedup_comparison': not distributed,
                      'stage_inputs': stage_inputs or {}},
        'audit_timing_scope': 'audit_seconds are worker-stage elapsed values; audit_groups wall_seconds replace overlapping members in audit_wall_seconds. audit_profiles are disjoint subphases already included in their worker elapsed values, never additional wall time or deterministic evidence. Build plus audit wall intervals do not overlap within one scenario. An opted-in cache recovery pair may overlap the first sealed scenario\'s read-only public audits with the next build. scenario_pipeline measures the pair through result reading and parent verification, before private workspace cleanup. All nine subprocess values are cumulative work, not workflow elapsed time.',
    }
    for key in ('paging_verification', 'japanese_verification', 'japanese_learning_verification', 'pitch_accent_verification'):
        report[key] = candidate.get(key)
    report['layer_cache_scope'] = ('isolated verified DB snapshots in separate jobs; correctness observations only; no cross-runner speedup percentage'
                                   if distributed else 'local content-addressed layers on same runner; includes hashing and SQLite checks; excludes Actions remote cache upload/download; fresh public export every scenario')
    report['export_cache_scope'] = ('one early independently audited pending JSON seed, accepted against the strict cold reference before independent copies for warm and ordered missing/corrupt repairs on one recovered cache; post-build read-only audits may overlap the next repair when explicitly enabled; complete dynamic output, seal and audits rerun; no cross-runner speedup percentage'
                                    if distributed else 'same verified warm database layers; stable JSON restore uses checked copies; dynamic Chinese output and full seal rerun; cold seed includes verified cache saving; missing and corrupt core files rebuild independently; Actions upload/download excluded')
    if not distributed:
        cold = after['cold_build_total']
        report['layer_cache_reduction_percent'] = {key: round(100 * (cold - value['phase_seconds']['cold_build_total']) / cold, 2)
                                                   for key, value in report['layer_cache_scenarios'].items()}
        warm = report['layer_cache_scenarios']['warm']['phase_seconds']['cold_build_total']
        report['export_cache_reduction_percent'] = {key: round(100 * (warm - value['phase_seconds']['cold_build_total']) / warm, 2)
                                                    for key, value in report['export_cache_scenarios'].items()}
    evidence_file = args.output.with_name(args.output.stem + '-evidence.json')
    scenarios_file = args.output.with_name(args.output.stem + '-scenarios.json')
    write_record(evidence_file, {'baseline': reference, 'candidate': candidate})
    write_record(scenarios_file, {name: records[name]['evidence'] for name in SCENARIOS})
    report['actual_and_normalized_evidence'] = {'file': evidence_file.name, 'sha256': file_info(evidence_file)['sha256']}
    report['scenario_evidence'] = {'file': scenarios_file.name, 'sha256': file_info(scenarios_file)['sha256'],
                                    'digests': {name: evidence_digest(records[name]['evidence']) for name in SCENARIOS}}
    write_record(args.output, report)
    print(json.dumps({'equivalent': True, 'scenarios': list(SCENARIOS), 'report': file_info(args.output)}), flush=True)
    return report


def stage_assemble(args):
    reference = load_reference(args, verify_inputs=False)
    records = dict(reference['runs'])
    inputs = {**reference['stage_inputs'], 'seed': args.state_sha256,
              'json-seed': args.json_seed_result_sha256, 'json-snapshot': args.json_snapshot_sha256}
    seed, _ = load_json_seed(args, reference)
    require(not records.keys() & seed['runs'].keys(), 'duplicate assembled JSON seed scenario')
    records.update(seed['runs'])
    layer_bytes = None
    for stage, path, wanted in (('db-cache', args.db_result, args.db_result_sha256),
                                ('json-warm', args.json_warm_result, args.json_warm_result_sha256),
                                ('json-recovery', args.json_recovery_result, args.json_recovery_result_sha256)):
        extras = {'reference_sha256', 'cache_bytes'}
        if stage != 'db-cache':
            extras.update(('json_seed_sha256', 'snapshot_sha256'))
        branch = read_stage(path, wanted, stage, BRANCH_SCENARIOS[stage], extras)
        require(branch['reference_sha256'] == args.state_sha256 and exact(branch['context'], reference['context']),
                'cache branch belongs to another execution, source, code or runtime')
        if stage == 'db-cache':
            layer_bytes = branch['cache_bytes']
        else:
            require(branch['json_seed_sha256'] == args.json_seed_result_sha256
                    and branch['snapshot_sha256'] == args.json_snapshot_sha256,
                    'JSON branch is not bound to the same sealed JSON seed')
            require(type(branch['cache_bytes']) is int and branch['cache_bytes'] == seed['cache_bytes'],
                    'JSON branch cache size differs from seed')
        require(not records.keys() & branch['runs'].keys(), 'duplicate assembled build scenario')
        records.update(branch['runs']); inputs[stage] = wanted
    return complete_report(args, reference['context'], records, distributed=True,
                           layer_bytes=layer_bytes, export_bytes=seed['cache_bytes'], stage_inputs=inputs)


def run_all(args):
    context = input_context(args)
    records = paired_builds(args, context)
    layers = (args.work / 'layers').resolve()
    require(not layers.exists() and not layers.is_symlink(), 'DB seed must start with an empty layer cache')
    records.update(db_builds(args, layers, records['candidate']['evidence'], context, SCENARIOS[2:5]))
    layer_bytes = {kind: sum(path.stat().st_size for path in (layers / kind).rglob('*') if path.is_file())
                   for kind in ('master', 'examples', 'chinese')}
    cores, export_bytes = json_builds(args, layers, records['candidate']['evidence'], context)
    records.update(cores)
    return complete_report(args, context, records, distributed=False,
                           layer_bytes=layer_bytes, export_bytes=export_bytes)

def main():
    if len(sys.argv)>1 and sys.argv[1]=='--single':
        _,_,root,source,tomoshi,work,producer,out,matching_policy,frozen_lock,*cache=sys.argv
        if len(cache)>4:raise ValueError('unexpected cache arguments')
        layer=Path(cache[0]) if cache and cache[0]!='-' else None
        export=Path(cache[1]) if len(cache)>1 and cache[1]!='-' else None
        japanese=Path(cache[2]) if len(cache)>2 and cache[2]!='-' else None
        audit_workers=int(cache[3]) if len(cache)>3 else 2
        with build_pipeline.child_channel() as ready:
            r=single(Path(root),Path(source),Path(tomoshi),Path(work),producer,layer,matching_policy,
                     frozen_lock=Path(frozen_lock),export_cache=export,japanese_sources=japanese,audit_workers=audit_workers,
                     ready=ready)
        Path(out).write_text(json.dumps(r,ensure_ascii=False,allow_nan=False))
        print('Completed',root,json.dumps(r['phase_seconds']),flush=True)
        return
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--stage', choices=('all','cold','db-seed','seed','db-cache','json-seed',
                                      'json-warm','json-recovery','assemble'), default='all',
                   help='all retains nine sequential builds; early JSON seed awaits strict cold comparison before consumers')
    for name in ('baseline','candidate','source','tomoshi','work','output','retain-candidate','frozen-lock',
                 'japanese-sources','state-dir','db-state-dir','json-state-dir','cold-result','db-seed-result',
                 'db-result','json-seed-result','json-snapshot','json-warm-result','json-recovery-result'):
        p.add_argument('--'+name,type=Path)
    for name in ('candidate-producer','baseline-producer','execution-id','state-sha256',
                 'cold-result-sha256','db-seed-result-sha256','db-result-sha256','json-seed-result-sha256',
                 'json-snapshot-sha256','json-warm-result-sha256','json-recovery-result-sha256'):
        p.add_argument('--'+name)
    p.add_argument('--audit-workers',type=int,choices=(1,2),default=2,
                   help='read-only optional-layer audit processes, independently rerun for every candidate')
    p.add_argument('--overlap-cache-audits', action='store_true',
                   help='only db-cache/json-recovery: overlap a sealed scenario\'s public audits with the next build')
    a=p.parse_args()
    if a.overlap_cache_audits and a.stage not in ('db-cache', 'json-recovery'):
        p.error('--overlap-cache-audits is only valid for db-cache or json-recovery')
    required=['candidate']
    if a.stage!='seed':required.append('output')
    builds=a.stage not in ('seed','assemble')
    if builds:
        required+=['source','tomoshi','work','candidate_producer','frozen_lock','japanese_sources']
    if a.stage in ('all','cold'):required+=['baseline','baseline_producer']
    if a.stage!='all':required+=['execution_id']
    if a.stage not in ('all','cold','json-seed'):required+=['state_dir']
    if a.stage=='seed':required+=['cold_result','cold_result_sha256','db_seed_result','db_seed_result_sha256']
    if a.stage in BRANCH_SCENARIOS:required+=['db_state_dir']
    if a.stage in ('db-cache','json-warm','json-recovery'):required+=['state_sha256']
    if a.stage=='json-seed':required+=['db_seed_result','db_seed_result_sha256']
    if a.stage in ('json-seed','json-warm','json-recovery'):required+=['json_state_dir']
    if a.stage in ('json-warm','json-recovery','assemble'):
        required+=['json_seed_result','json_seed_result_sha256','json_snapshot','json_snapshot_sha256']
    if a.stage=='assemble':
        required+=['state_sha256','db_result','db_result_sha256','json_warm_result','json_warm_result_sha256',
                   'json_recovery_result','json_recovery_result_sha256']
    missing=[name.replace('_','-') for name in required if getattr(a,name) is None]
    if missing:p.error('required for '+a.stage+': '+', '.join('--'+name for name in missing))
    if a.stage=='json-seed':
        require(a.state_dir is None and a.state_sha256 is None,
                'pending JSON seed must not consume a strict reference')
    if a.execution_id is None:a.execution_id='local-'+uuid.uuid4().hex
    require(re.fullmatch('[A-Za-z0-9_.:-]{1,200}',a.execution_id), 'invalid execution identity')
    for name in ('candidate_producer','baseline_producer'):
        value=getattr(a,name)
        if value is not None:require(re.fullmatch('[a-f0-9]{64}',value), 'invalid '+name)
    for name in ('state_sha256','cold_result_sha256','db_seed_result_sha256','db_result_sha256',
                 'json_seed_result_sha256','json_snapshot_sha256','json_warm_result_sha256','json_recovery_result_sha256'):
        value=getattr(a,name)
        if value is not None:require(re.fullmatch('[a-f0-9]{64}',value), 'invalid '+name)
    for name in ('baseline','candidate','source','tomoshi','work','output','retain_candidate','frozen_lock',
                 'japanese_sources','state_dir','db_state_dir','json_state_dir','cold_result','db_seed_result',
                 'db_result','json_seed_result','json_snapshot','json_warm_result','json_recovery_result'):
        value=getattr(a,name)
        if value is not None:
            require(not value.is_symlink(), 'stage path must not be a symlink: '+name)
            setattr(a,name,value.resolve())
    if a.output is not None:
        require(not a.output.exists() and not a.output.is_symlink(), 'output already exists')
        if a.stage=='seed':require(a.output==a.state_dir/'reference.json', 'seed output is state-dir/reference.json')
    if builds:
        require(not a.work.is_symlink(), 'work directory must not be a symlink')
        a.work.mkdir(parents=True,exist_ok=True)
        for name in ('state_dir','db_state_dir','json_state_dir'):
            folder=getattr(a,name)
            if folder is not None:
                require(not a.work.is_relative_to(folder) and not folder.is_relative_to(a.work),
                        'work and shared state directories must not overlap')
    if a.stage=='all':return run_all(a)
    if a.stage=='cold':return stage_cold(a)
    if a.stage=='db-seed':return stage_db_seed(a)
    if a.stage=='seed':return stage_seed(a)
    if a.stage=='db-cache':return stage_db_cache(a)
    if a.stage=='json-seed':return stage_json_seed(a)
    if a.stage=='assemble':return stage_assemble(a)
    return stage_json_branch(a)

if __name__=='__main__':main()
