"""V1.6 dictionary catalog: shared public export and loopback-only private API."""
import argparse, json, sqlite3, re, tempfile, shutil, hashlib, multiprocessing
from concurrent.futures import ProcessPoolExecutor
from contextlib import closing, ExitStack
from collections import defaultdict
from itertools import islice
from pathlib import Path
from threading import RLock
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from urllib.parse import urlsplit, parse_qs, unquote
try:
    from .frequencies import ro, norm, dictionary_lookup, digest
    from .chinese import lookup as chinese_lookup, lookup_many as chinese_lookup_many, import_translations, import_notes, DDL as CHINESE_DDL, NOTE_TABLES
    from .priority import tomoshi_pairs, candidates
    from .kana_index import GROUPS, collect_kana, paginate, shard_name
    from .json_shards import JsonShards
    from .pos_index import POS_GROUPS, groups_for, entry_groups, collect_pos, write_pos_index
except ImportError:
    from frequencies import ro, norm, dictionary_lookup, digest
    from chinese import lookup as chinese_lookup, lookup_many as chinese_lookup_many, import_translations, import_notes, DDL as CHINESE_DDL, NOTE_TABLES
    from priority import tomoshi_pairs, candidates
    from kana_index import GROUPS, collect_kana, paginate, shard_name
    from json_shards import JsonShards
    from pos_index import POS_GROUPS, groups_for, entry_groups, collect_pos, write_pos_index

LICENSE='https://creativecommons.org/licenses/by-sa/4.0/'
CREDITS={'dictionary':'JMdict © EDRDG — https://www.edrdg.org/ ; CC BY-SA 4.0', 'examples':'Tanaka Corpus / Tatoeba — https://tatoeba.org/ ; CC BY (source IDs retained)', 'chinese':'Tomoshi (Y1Z), JMdict-derived Chinese glosses and usage notes; CC BY-SA 4.0', 'levels':'Community estimates: Jonathan Waller / tanos.co.uk lineage, yomitan-jlpt-vocab via Tomoshi; CC BY-SA 4.0; not official JLPT lists'}

def meta(db): return dict(db.execute('SELECT key,value FROM metadata'))
def js(value): return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def qrows(db,sql,args=()):
    cur=db.execute(sql,args); keys=[x[0] for x in cur.description]
    return [dict(zip(keys,row)) for row in cur]

def example_query(db):
    cols={r[1] for r in db.execute('PRAGMA table_info(examples)')}
    if 'japanese' in cols:
        sql="SELECT s.master_sense AS sense,e.source_type,e.source_id,e.japanese AS ja,e.english AS en,s.ex_text AS target FROM sense_examples s JOIN examples e ON s.example_id=e.id WHERE s.ent_seq=? AND s.alignment='aligned' ORDER BY s.master_sense,s.ordinal"
    else: # local V1.1 integrated validation layout, not required by public workflow
        sql="SELECT s.master_sense AS sense,e.source_type,e.source_id,e.ja,e.en,s.target FROM sense_examples s JOIN examples e USING(example_id) WHERE s.ent_seq=? AND s.status='aligned' ORDER BY s.master_sense,s.ordinal"
    return sql

def example_rows(db,eid,sql=None):
    return qrows(db,sql if sql is not None else example_query(db),(eid,))

EXPORT_BATCH_ENTRIES=512

def checked_ids(ids):
    ids=tuple(ids)
    if len(ids)>EXPORT_BATCH_ENTRIES or len(set(ids))!=len(ids) or any(type(i) is not int for i in ids):
        raise ValueError('invalid export batch IDs')
    return ids

def batch_rows(db,sql,ids,objects=False):
    groups=defaultdict(list)
    if not ids:return groups
    cur=db.execute(sql.format(','.join('?' for _ in ids)),ids)
    keys=[x[0] for x in cur.description[1:]] if objects else None
    for r in cur:
        groups[r[0]].append(dict(zip(keys,r[1:])) if objects else r[1:])
    return groups

def example_rows_many(db,ids,sql):
    ids=checked_ids(ids)
    # Preserve the legacy and NG projections, including their JSON field names.
    query=sql.replace('SELECT ','SELECT s.ent_seq,',1).replace('s.ent_seq=?','s.ent_seq IN ({})',1)
    query=query.replace('ORDER BY s.master_sense,s.ordinal','ORDER BY s.ent_seq,s.master_sense,s.ordinal,s.rowid',1)
    return batch_rows(db,query,ids,objects=True)

class Catalog:
    def __init__(self, master, **paths):
        self.master=Path(master); self.paths={k:Path(v) for k,v in paths.items() if v is not None}
        with closing(ro(master)) as db:
            self.metadata=meta(db); self.count=db.execute('SELECT count(*) FROM entries').fetchone()[0]
        for key,path in self.paths.items():
            if key not in ('examples','chinese','exams','priority','frequency'): raise ValueError('unknown sidecar')
            with closing(ro(path)) as db:
                if key=='frequency': continue
                md=meta(db); source=md.get('master_source_sha256',md.get('sha256') if key=='examples' else None)
                if source!=self.metadata['sha256']: raise ValueError(f'{key} master snapshot mismatch')
        # Sidecars are immutable for the lifetime of this server. Per-instance
        # caches avoid retaining unrelated server instances in method decorators.
        self._index_lock=RLock()
        self._kana=None;self._pos=None
        self._pos_members={};self._level_members={}
        self._last_browse=None
    def manifest(self):
        return dict(mode='local',snapshot=self.metadata['sha256'],created=self.metadata['created'],entries=self.count,sources=['dictionary',*self.paths],credits=CREDITS,license=LICENSE,kanaIndex=True,posIndex=True)
    def search(self,q,reading='',limit=60,level='',pos=''):
        key=norm(q or reading); read=norm(reading); limit=max(1,min(100,int(limit)))
        if pos and pos not in POS_GROUPS: raise ValueError('invalid POS')
        if len(key)>100 or len(read)>100 or (not key and not level and not pos): return []
        allowed=self.pos_membership(pos) if pos else None
        if level and level not in ('N1','N2','N3','N4','N5'): raise ValueError('invalid level')
        with ExitStack() as stack:
            m=stack.enter_context(closing(ro(self.master)))
            if level and 'priority' not in self.paths:return []
            ids=self.level_membership(level) if level else None
            result=[]; seen=set()
            if not key:
                source=iter(self.pos_rows()[pos or 'all'])
            else:
                source=m.execute('SELECT ent_seq,form,reading FROM search_pairs WHERE form_key>=? AND form_key<? AND (?="" OR reading_key=?) ORDER BY (form_key=?) DESC,form_key,ent_seq,reading_key',(key,key+chr(0x10ffff),read,read,key))
            for eid,form,kana in source:
                if eid in seen or (ids is not None and eid not in ids) or (allowed is not None and eid not in allowed) or (read and norm(kana)!=read): continue
                seen.add(eid); result.append(dict(id=eid,form=form,reading=kana))
                if len(result)>=limit: break
            return result
    def kana_rows(self):
        with self._index_lock:
            if self._kana is None:
                with closing(ro(self.master)) as db:
                    self._kana=collect_kana(db.execute('SELECT ent_seq,form,reading FROM search_pairs'))
            return self._kana
    def pos_rows(self):
        with self._index_lock:
            if self._pos is None:
                codes=defaultdict(list)
                with closing(ro(self.master)) as db:
                    for eid,value in db.execute("SELECT ent_seq,value FROM annotations WHERE scope='sense' AND tag='pos'"):
                        codes[eid].append(value)
                self._pos=collect_pos(self.kana_rows(),{eid:groups_for(values) for eid,values in codes.items()})
            return self._pos
    def pos_membership(self,pos):
        if pos not in POS_GROUPS:raise ValueError('invalid POS')
        with self._index_lock:
            if pos not in self._pos_members:
                self._pos_members[pos]=frozenset(r[0] for r in self.pos_rows()[pos])
            return self._pos_members[pos]
    def level_membership(self,level):
        if level not in ('N1','N2','N3','N4','N5'):raise ValueError('invalid level')
        with self._index_lock:
            if level not in self._level_members:
                if 'priority' not in self.paths:self._level_members[level]=frozenset()
                else:
                    with closing(ro(self.paths['priority'])) as db:
                        self._level_members[level]=frozenset(r[0] for r in db.execute('SELECT DISTINCT resolved_ent_seq FROM level_records WHERE resolved_ent_seq IS NOT NULL AND level=?',(level,)))
            return self._level_members[level]
    def browse(self,group,level='',page=1,pos=''):
        if group not in (*GROUPS,'all') or (level and level not in ('N1','N2','N3','N4','N5')) or (pos and pos not in POS_GROUPS):raise ValueError('invalid kana group, level or POS')
        key=(group,level,pos)
        with self._index_lock:
            if self._last_browse is not None and self._last_browse[0]==key:
                rows=self._last_browse[1]
            else:
                rows=self.pos_rows()[pos or 'all'] if group=='all' else self.kana_rows()[group]
                if pos and group!='all':
                    allowed=self.pos_membership(pos);rows=[r for r in rows if r[0] in allowed]
                if level:
                    allowed=self.level_membership(level);rows=[r for r in rows if r[0] in allowed]
                # Keep only one filtered combination; no unbounded cross-product.
                self._last_browse=(key,rows)
        return paginate(rows,page)
    def detail(self,eid):
        with ExitStack() as stack:
            m=stack.enter_context(closing(ro(self.master)))
            if not m.execute('SELECT 1 FROM entries WHERE ent_seq=?',(eid,)).fetchone(): return None
            result=base_entry(m,eid)
            for key,path in self.paths.items():
                db=stack.enter_context(closing(ro(path)))
                if key=='examples': result['examples']=example_rows(db,eid)
                elif key=='chinese': result.update({k:v for k,v in chinese_lookup(db,eid).items() if k in ('translations','notes')})
                elif key=='frequency': result['frequencies']=dictionary_lookup(db,m,eid)
                elif key=='priority':
                    result['levels']=qrows(db,'SELECT source,level FROM level_records WHERE resolved_ent_seq=? ORDER BY source,level',(eid,))
                    row=db.execute("SELECT tier,score,features_json FROM priorities WHERE kind='dictionary' AND ent_seq=?",(eid,)).fetchone()
                    if row: result['priority']=dict(tier=row[0],score=row[1],features=json.loads(row[2]))
                elif key=='exams':
                    result['examEvidence']=qrows(db,"SELECT w.word_id,w.lemma,e.session,e.role,e.evidence_class,coalesce(r.status,'unreviewed') AS review_status,(SELECT count(*) FROM candidates WHERE word_id=w.word_id) AS candidates FROM candidates c JOIN words w USING(word_id) JOIN events e USING(word_id) LEFT JOIN event_reviews r ON r.event_id=e.id WHERE c.ent_seq=? ORDER BY e.session DESC",(eid,))
            return result
    def ranked(self,limit=100):
        if 'priority' not in self.paths: return []
        with closing(ro(self.paths['priority'])) as p,closing(ro(self.master)) as m:
            out=[]
            for eid,tier,score in p.execute("SELECT ent_seq,tier,score FROM priorities WHERE kind='dictionary' ORDER BY CASE tier WHEN 'S' THEN 0 WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'P' THEN 3 WHEN 'C' THEN 4 ELSE 5 END,score DESC,ent_seq LIMIT ?",(min(100,max(1,int(limit))),)):
                row=m.execute('SELECT form,reading FROM search_pairs WHERE ent_seq=? ORDER BY (form!=reading) DESC,form,reading LIMIT 1',(eid,)).fetchone()
                if row: out.append(dict(id=eid,form=row[0],reading=row[1],tier=tier,score=score))
            return out

def assemble_entry(eid,forms,readings,sense_rows,gloss_rows,annotation_rows,pairs):
    senses={r[0]:dict(id=r[0],glosses=[],pos=[],restrictions=[],notes=[]) for r in sense_rows}
    for n,lang,kind,text in gloss_rows:
        if lang in ('eng','zho','jpn'): senses[n]['glosses'].append(dict(lang=lang,text=text,kind=kind))
    for n,tag,value in annotation_rows:
        if tag=='pos': senses[n]['pos'].append(value.strip('&;'))
        elif tag in ('stagk','stagr'): senses[n]['restrictions'].append(dict(type=tag,value=value))
        elif tag in ('misc','field','dial','s_inf'): senses[n]['notes'].append(value)
    prev=[]
    for s in senses.values():
        if not s['pos']: s['pos']=prev
        prev=s['pos']
    return dict(id=eid,forms=[r[0] for r in forms],readings=[r[0] for r in readings],
                pairs=pairs,senses=list(senses.values()))

def base_entry(db,eid):
    # Keep the local API's single-entry retrieval path.
    args=(eid,)
    return assemble_entry(eid,
        db.execute('SELECT form FROM forms WHERE ent_seq=? ORDER BY ordinal',args),
        db.execute('SELECT reading FROM readings WHERE ent_seq=? ORDER BY ordinal',args),
        db.execute('SELECT sense_no FROM senses WHERE ent_seq=? ORDER BY sense_no',args),
        db.execute('SELECT sense_no,lang,kind,text FROM glosses WHERE ent_seq=? ORDER BY sense_no,ordinal',args),
        db.execute("SELECT ordinal,tag,value FROM annotations WHERE ent_seq=? AND scope='sense'",args),
        qrows(db,'SELECT form,reading FROM search_pairs WHERE ent_seq=? ORDER BY form,reading',args))

def base_entries(db,ids):
    """Six bounded queries for the whole export chunk, not six per entry."""
    ids=checked_ids(ids)
    forms=batch_rows(db,'SELECT ent_seq,form FROM forms WHERE ent_seq IN ({}) ORDER BY ent_seq,ordinal',ids)
    readings=batch_rows(db,'SELECT ent_seq,reading FROM readings WHERE ent_seq IN ({}) ORDER BY ent_seq,ordinal',ids)
    senses=batch_rows(db,'SELECT ent_seq,sense_no FROM senses WHERE ent_seq IN ({}) ORDER BY ent_seq,sense_no',ids)
    gloss=batch_rows(db,"SELECT ent_seq,sense_no,lang,kind,text FROM glosses WHERE ent_seq IN ({}) AND lang IN ('eng','zho','jpn') ORDER BY ent_seq,sense_no,ordinal",ids)
    annotations=batch_rows(db,"SELECT ent_seq,ordinal,tag,value FROM annotations WHERE ent_seq IN ({}) AND scope='sense' ORDER BY ent_seq,ordinal,rowid",ids)
    pairs=batch_rows(db,'SELECT ent_seq,form,reading FROM search_pairs WHERE ent_seq IN ({}) ORDER BY ent_seq,form,reading',ids,objects=True)
    for eid in ids:
        yield assemble_entry(eid,forms.get(eid,()),readings.get(eid,()),senses.get(eid,()),gloss.get(eid,()),annotations.get(eid,()),pairs.get(eid,[]))

def open_tomoshi(master,tomoshi,db):
    db.executescript(CHINESE_DDL); db.execute('CREATE TABLE public_levels(ent_seq INTEGER PRIMARY KEY,level TEXT NOT NULL)')
    with closing(ro(tomoshi)) as t:
        for name in ('entries','zh_defs','vocab_jlpt',*NOTE_TABLES):
            row=t.execute('SELECT license,source_db,attribution FROM table_licenses WHERE table_name=?',(name,)).fetchone()
            if not row or row[0]!='CC-BY-SA-4.0': raise ValueError('public table license not allowlisted: '+name)
            db.execute('INSERT INTO source_tables VALUES(?,?,?,?)',(name,*row))
        links,entry_statuses,sense_statuses=import_translations(db,master,t)
        note_counts,note_links=import_notes(db,master,t,links)
        db.execute("CREATE INDEX entry_links_master ON entry_links(ent_seq)")
        for sid,level in t.execute('SELECT entry_id,level FROM vocab_jlpt'):
            if links.get(sid) is not None and level in ('N1','N2','N3','N4','N5'):
                db.execute('INSERT INTO public_levels VALUES(?,?)',(links[sid],level))
        db.commit()
    return {'translation_statuses':{'entry_links':entry_statuses,'sense_statuses':sense_statuses},
            'note_statuses':{'counts':note_counts,'links':note_links}}

def export(master,output,examples=None,tomoshi=None):
    """Whitelist-only public derivative; never accepts exams, frequencies or private scores."""
    return _export(master,output,examples,tomoshi)

def write_public_indices(db,root,levels,pos_tags=None):
    """Independent search/kana/POS outputs. The input database is read-only."""
    indices=JsonShards(root/'search',256)
    for eid,form,reading,key,rkey in db.execute('SELECT ent_seq,form,reading,form_key,reading_key FROM search_pairs ORDER BY form_key,ent_seq,reading_key'):
        if key:indices.add(ord(key[0])%256,[key,eid,form,reading,rkey,levels.get(eid,'')])
    indices.finish()
    if pos_tags is None:
        # Effective POS inheritance cannot introduce any new tag to the union
        # of an entry's explicitly annotated senses. Exclude non-sense tags.
        codes=defaultdict(set)
        for eid,value in db.execute("SELECT ent_seq,value FROM annotations WHERE scope='sense' AND tag='pos'"):
            codes[eid].add(value.strip('&;'))
        pos_tags={eid:groups_for(values) for eid,values in codes.items()}
        del codes
    kana_rows=collect_kana(db.execute('SELECT ent_seq,form,reading FROM search_pairs'))
    covered=len({r[0] for rows in kana_rows.values() for r in rows})
    for group,rows in kana_rows.items():
        (root/'kana'/shard_name(group)).write_text(js([(*r,levels.get(r[0],'')) for r in rows]),encoding='utf-8')
    kana_counts={g:len(rows) for g,rows in kana_rows.items()}
    pos_counts=write_pos_index(root,kana_rows,pos_tags,levels)
    return covered,kana_counts,pos_counts

def prepare_public_indices(master,root,levels):
    # Spawned worker owns its read-only connection and disjoint output paths.
    with closing(ro(master)) as db:
        return write_public_indices(db,root,levels)

def _export(master,output,examples=None,tomoshi=None,*,prepared_chinese=None,index_workers=1):
    # Internal only: the orchestrator creates this sidecar from the same read-only
    # master and allowlisted Tomoshi source inside its own temporary directory.
    # The public CLI/API cannot accept arbitrary prepared databases.
    if type(index_workers) is not int or index_workers not in (1,2):
        raise ValueError('index_workers must be 1 or 2')
    if prepared_chinese is not None and tomoshi is None:
        raise ValueError('prepared sidecar requires its Tomoshi source')
    output=Path(output)
    if output.exists(): raise FileExistsError(output)
    output.parent.mkdir(parents=True,exist_ok=True)
    tmp=Path(tempfile.mkdtemp(prefix='public-',dir=output.parent))
    try:
        with ExitStack() as stack:
            m=stack.enter_context(closing(ro(master))); md=meta(m)
            x=stack.enter_context(closing(ro(examples))) if examples else None
            if x is not None and meta(x).get('master_source_sha256',meta(x).get('sha256'))!=md['sha256']: raise ValueError('example snapshot mismatch')
            z=None; levels={}; sources=['dictionary']; extra_hashes=[]
            if x is not None: sources.append('examples'); extra_hashes.append(meta(x).get('source_sha256',meta(x).get('example_sha256','')))
            if tomoshi:
                extra_hashes.append(digest(tomoshi))
                if prepared_chinese is None:
                    z=stack.enter_context(closing(sqlite3.connect(str(tmp/'chinese.sqlite'))));open_tomoshi(m,tomoshi,z)
                else:
                    z=stack.enter_context(closing(ro(prepared_chinese)))
                levels=dict(z.execute('SELECT ent_seq,level FROM public_levels')); sources+=['chinese','levels']
            version=hashlib.sha256(js([md['sha256'],*extra_hashes,'catalog-4-pos']).encode()).hexdigest()[:20]
            root=tmp/version; (root/'entries').mkdir(parents=True); (root/'search').mkdir(); (root/'levels').mkdir(); (root/'kana').mkdir()
            future=None
            if index_workers==2:
                pool=stack.enter_context(ProcessPoolExecutor(max_workers=1,mp_context=multiprocessing.get_context('spawn')))
                future=pool.submit(prepare_public_indices,Path(master),root,levels)
            buckets=JsonShards(root/'entries',1024); level_rows=defaultdict(list); pos_tags={}; count=0; chinese_count=0; ex_count=0
            example_sql=example_query(x) if x is not None else None
            entry_ids=(r[0] for r in m.execute('SELECT ent_seq FROM entries ORDER BY ent_seq'))
            while ids:=tuple(islice(entry_ids,EXPORT_BATCH_ENTRIES)):
                example_batch=example_rows_many(x,ids,example_sql) if x is not None else {}
                chinese_batch=chinese_lookup_many(z,ids) if z is not None else {}
                for row in base_entries(m,ids):
                    eid=row['id']
                    if future is None:pos_tags[eid]=entry_groups(row)
                    if x is not None:
                        row['examples']=example_batch.get(eid,[]);ex_count+=bool(row['examples'])
                    if z is not None:
                        zz=chinese_batch.get(eid)
                        row['translations']=zz['translations'] if zz else []
                        row['notes']=zz['notes'] if zz else []
                        chinese_count+=bool(row['translations'])
                    if eid in levels:
                        level=levels[eid];row['levels']=[dict(source='Tomoshi/community',level=level)]
                        level_rows[level].append([eid,(row['forms'] or row['readings'])[0],row['readings'][0]])
                    buckets.add(eid%1024,row);count+=1
            buckets.finish(); del buckets
            for level,rows in level_rows.items(): (root/'levels'/f'{level}.json').write_text(js(rows),encoding='utf-8')
            if future is not None:
                covered,kana_counts,pos_counts=future.result()
            else:
                covered,kana_counts,pos_counts=write_public_indices(m,root,levels,pos_tags)
            if covered!=count:raise ValueError('kana index does not cover all dictionary entries')
            manifest=dict(posIndex=True,posCounts=pos_counts,kanaIndex=True,kanaCounts=kana_counts,mode='public',snapshot=md['sha256'],created=md['created'],version=version,entries=count,levelCount=len(levels),chineseCount=chinese_count,exampleCount=ex_count,sources=sources,credits={k:CREDITS[k] for k in sources},license=LICENSE,modifications='Restructured into JSON shards; selected languages, aligned example and Chinese senses, filtered unresolved links, indexed form/reading and source POS; no official JLPT data.')
            (tmp/'manifest.json').write_text(js(manifest),encoding='utf-8')
        (tmp/'chinese.sqlite').unlink(missing_ok=True)
        size=sum(p.stat().st_size for p in tmp.rglob('*') if p.is_file())
        if size>750*1024*1024: raise ValueError('public export exceeds size budget')
        tmp.rename(output); return {**manifest,'bytes':size}
    finally:
        if tmp.exists(): shutil.rmtree(tmp)

def handler(catalog,dist):
    dist=Path(dist).resolve()
    class Handler(SimpleHTTPRequestHandler):
        def __init__(self,*a,**kw): super().__init__(*a,directory=str(dist),**kw)
        def do_GET(self):
            port=self.server.server_port
            if self.headers.get('Host') not in (f'127.0.0.1:{port}',f'localhost:{port}'):
                self.send_error(403); return
            u=urlsplit(self.path)
            if u.path.startswith('/api/'):
                params=parse_qs(u.query); get=lambda k,d='': params.get(k,[d])[0]
                try:
                    if u.path=='/api/manifest': value=catalog.manifest()
                    elif u.path=='/api/search': value=catalog.search(get('q'),get('reading'),get('limit','60'),get('level'),get('pos'))
                    elif u.path=='/api/kana': value=catalog.browse(get('group'),get('level'),get('page','1'),get('pos'))
                    elif u.path=='/api/ranked': value=catalog.ranked(get('limit','100'))
                    elif re.fullmatch(r'/api/entry/[0-9]+',u.path): value=catalog.detail(int(u.path.rsplit('/',1)[1]))
                    else: self.send_error(404); return
                    if value is None: self.send_error(404); return
                    payload=js(value).encode(); self.send_response(200); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Cache-Control','no-store'); self.send_header('Content-Length',str(len(payload))); self.end_headers(); self.wfile.write(payload)
                except (ValueError,OverflowError): self.send_error(400)
                return
            path=Path(self.translate_path(u.path)).resolve()
            if not path.is_relative_to(dist) or (path.is_dir() and not (path/'index.html').exists()): self.send_error(404); return
            super().do_GET()
        def do_HEAD(self): self.send_error(405)
    return Handler

def main():
    p=argparse.ArgumentParser(description=__doc__); subs=p.add_subparsers(dest='command',required=True)
    e=subs.add_parser('export'); e.add_argument('master'); e.add_argument('output'); e.add_argument('--examples'); e.add_argument('--tomoshi')
    s=subs.add_parser('serve'); s.add_argument('master'); s.add_argument('dist'); s.add_argument('--port',type=int,default=8765)
    for key in ('examples','chinese','frequency','exams','priority'): s.add_argument('--'+key)
    a=p.parse_args()
    if a.command=='export': print(js(export(a.master,a.output,a.examples,a.tomoshi)))
    else:
        c=Catalog(a.master,**{k:getattr(a,k) for k in ('examples','chinese','frequency','exams','priority')})
        with ThreadingHTTPServer(('127.0.0.1',a.port),handler(c,a.dist)) as server:
            print(f'http://127.0.0.1:{server.server_port}/',flush=True); server.serve_forever()
if __name__=='__main__': main()
