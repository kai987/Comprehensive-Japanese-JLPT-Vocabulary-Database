"""Loopback-only catalog query service and HTTP boundary."""
import json,re
from contextlib import closing, ExitStack
from collections import defaultdict, OrderedDict
from copy import deepcopy
from pathlib import Path
from threading import RLock
from http.server import SimpleHTTPRequestHandler
from urllib.parse import urlsplit,parse_qs
try:
    from . import expression_examples
    from .frequencies import ro,norm,dictionary_lookup
    from .chinese import lookup as chinese_lookup,lookup_translations
    from .kana_index import GROUPS,collect_kana,paginate
    from .pos_index import POS_GROUPS,groups_for,collect_pos
    from .catalog_common import LICENSE,CREDITS,meta,js,qrows,base_entry,example_rows
except ImportError:
    import expression_examples
    from frequencies import ro,norm,dictionary_lookup
    from chinese import lookup as chinese_lookup,lookup_translations
    from kana_index import GROUPS,collect_kana,paginate
    from pos_index import POS_GROUPS,groups_for,collect_pos
    from catalog_common import LICENSE,CREDITS,meta,js,qrows,base_entry,example_rows

class Catalog:
    def __init__(self, master, *, japanese_catalog=None, **paths):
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
        self._japanese=None;self._japanese_buckets=OrderedDict();self._japanese_learning=None;self._pitch=None
        if japanese_catalog is not None:
            try:
                from . import public_catalog
                from .japanese_layer import validate_layer
            except ImportError:
                import public_catalog
                from japanese_layer import validate_layer
            root=Path(japanese_catalog)
            inventory=json.loads((root/public_catalog.INVENTORY).read_text(encoding='utf-8'))
            public_catalog.check(root,inventory['producer'])
            manifest=json.loads((root/'manifest.json').read_text(encoding='utf-8'))
            if manifest['snapshot']!=self.metadata['sha256'] or manifest.get('japaneseIndex')!=1:
                raise ValueError('Japanese catalog snapshot/capability mismatch')
            version=root/manifest['version'];validate_layer(version,manifest)
            sources=json.loads((version/'japanese/sources.json').read_text(encoding='utf-8'))
            self._japanese=(version,manifest,sources)
            if manifest.get('japaneseLearning')==1:
                try:from .japanese_learning import FILENAME,validate_layer as validate_learning
                except ImportError:from japanese_learning import FILENAME,validate_layer as validate_learning
                validate_learning(version,manifest)
                notes=defaultdict(list)
                for row in json.loads((version/FILENAME).read_text(encoding='utf-8')):notes[row['id']].append(row)
                self._japanese_learning=dict(notes)
            if manifest.get('pitchAccent')==1:
                self._pitch=({row['id']:row['patterns'] for row in json.loads((version/'pitch-accent.json').read_text(encoding='utf-8'))},
                             json.loads((version/'pitch-accent-sources.json').read_text(encoding='utf-8')))
    def manifest(self):
        result=dict(mode='local',snapshot=self.metadata['sha256'],created=self.metadata['created'],entries=self.count,sources=['dictionary',*self.paths],credits=CREDITS,license=LICENSE,kanaIndex=True,posIndex=True)
        if self._japanese:result.update({k:v for k,v in self._japanese[1].items() if k.startswith('japanese')})
        if self._pitch:result.update({k:v for k,v in self._japanese[1].items() if k.startswith('pitchAccent')})
        return result
    def japanese_detail(self,eid,*,study=False):
        if self._japanese is None:return {}
        version,_,sources=self._japanese;bucket=eid%256
        with self._index_lock:
            if bucket not in self._japanese_buckets:
                rows=json.loads((version/'japanese/entries'/f'{bucket}.json').read_text(encoding='utf-8'))
                self._japanese_buckets[bucket]={row['id']:row['definitions'] for row in rows}
                while len(self._japanese_buckets)>4:self._japanese_buckets.popitem(last=False)
            self._japanese_buckets.move_to_end(bucket)
            definitions=self._japanese_buckets[bucket].get(eid,[])
        result=dict(japaneseDefinitions=definitions,japaneseSources=sources,japaneseStatus='available' if definitions else 'missing')
        if study:
            return {'japaneseDefinitions': definitions, 'japaneseStatus': result['japaneseStatus']}
        if self._japanese_learning is not None:
            notes=self._japanese_learning.get(eid,[])
            result.update(japaneseLearningNotes=deepcopy(notes),japaneseLearningStatus='available' if notes else 'missing')
        if self._pitch is not None:
            patterns=self._pitch[0].get(eid,[])
            result.update(pitchAccents=deepcopy(patterns),pitchAccentSources=deepcopy(self._pitch[1]),
                          pitchAccentStatus='available' if patterns else 'missing')
        return result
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
                # The exact key is first in the BINARY prefix range. Preserve
                # insertion order for normalized aliases even on an ID lookup.
                args = (key, key + chr(0x10ffff), read, read)
                eligible = ids if ids is not None else allowed
                # Short prefixes can match tens of thousands of rows. Push
                # small filters into SQLite so rejected rows never cross the
                # Python boundary. Bound the parameters below SQLite's old 999 limit.
                clause = ''
                if len(key) <= 2 and eligible is not None:
                    if ids is not None and allowed is not None:
                        eligible = ids & allowed
                    if not eligible:
                        return []
                    if len(eligible) <= 800:
                        clause = 'AND ent_seq IN (' + ','.join('?' * len(eligible)) + ') '
                        args += tuple(eligible)
                source=m.execute("SELECT ent_seq,form,reading FROM search_pairs "
                                 "WHERE form_key>=? AND form_key<? AND (?='' OR reading_key=?) "
                                 + clause + "ORDER BY form_key,ent_seq,reading_key,rowid", args)
            for eid,form,kana in source:
                if eid in seen or (ids is not None and eid not in ids) or (allowed is not None and eid not in allowed) or (read and norm(kana)!=read): continue
                seen.add(eid); result.append(dict(id=eid,form=form,reading=kana))
                if len(result)>=limit: break
            return result
    def nearby(self, q, reading='', level='', pos=''):
        """Bounded candidates for the same display-only matcher used by public search."""
        word, read = norm(q), norm(reading)
        if not 2 <= len(word) <= 64 or len(read) > 100:
            return []
        allowed = self.pos_membership(pos) if pos else None
        levels = self.level_membership(level) if level else None
        first = word[0]
        rows = []
        with closing(ro(self.master)) as db:
            matches = db.execute(
                "SELECT form_key,ent_seq,form,reading,reading_key FROM search_pairs "
                "WHERE form_key>=? AND form_key<? AND (?='' OR reading_key=?) "
                "AND length(form_key) BETWEEN ? AND ? "
                "ORDER BY form_key,ent_seq,reading_key,rowid LIMIT 30000",
                (first, first+chr(0x10ffff), read, read, max(1,len(word)-7), len(word)+1))
            for key, eid, form, kana, rk in matches:
                if (allowed is not None and eid not in allowed) or (levels is not None and eid not in levels):
                    continue
                rows.append([key, eid, form, kana, rk, level])
        return rows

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
    def detail(self,eid,*,study=False):
        with ExitStack() as stack:
            m=stack.enter_context(closing(ro(self.master)))
            if not m.execute('SELECT 1 FROM entries WHERE ent_seq=?',(eid,)).fetchone(): return None
            result=base_entry(m,eid)
            if study:
                # Preserve every field in the card signature and all answer languages.
                if 'chinese' in self.paths:
                    db=stack.enter_context(closing(ro(self.paths['chinese'])))
                    result['translations']=lookup_translations(db,eid)
                result.update(self.japanese_detail(eid,study=True))
                return result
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
            result.update(self.japanese_detail(eid))
            if 'expression' in groups_for(code for sense in result['senses'] for code in sense['pos']):
                examples=expression_examples.matching(result,expression_examples.registry().get(eid))
                if examples:result['expressionExamples']=deepcopy(examples)
            if self._pitch is not None and not any(row['level'] in self._pitch[1][0]['scope'] for row in result.get('levels',[])):
                result.update(pitchAccents=[],pitchAccentSources=[],pitchAccentStatus='out_of_scope')
            return result
    def ranked(self,limit=100):
        if 'priority' not in self.paths: return []
        with closing(ro(self.paths['priority'])) as p,closing(ro(self.master)) as m:
            out=[]
            for eid,tier,score in p.execute("SELECT ent_seq,tier,score FROM priorities WHERE kind='dictionary' ORDER BY CASE tier WHEN 'S' THEN 0 WHEN 'A' THEN 1 WHEN 'B' THEN 2 WHEN 'P' THEN 3 WHEN 'C' THEN 4 ELSE 5 END,score DESC,ent_seq LIMIT ?",(min(100,max(1,int(limit))),)):
                row=m.execute('SELECT form,reading FROM search_pairs WHERE ent_seq=? ORDER BY (form!=reading) DESC,form,reading LIMIT 1',(eid,)).fetchone()
                if row: out.append(dict(id=eid,form=row[0],reading=row[1],tier=tier,score=score))
            return out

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
                    elif u.path=='/api/nearby': value=catalog.nearby(get('q'),get('reading'),get('level'),get('pos'))
                    elif u.path=='/api/kana': value=catalog.browse(get('group'),get('level'),get('page','1'),get('pos'))
                    elif u.path=='/api/ranked': value=catalog.ranked(get('limit','100'))
                    elif re.fullmatch(r'/api/entry/[0-9]+',u.path): value=catalog.detail(int(u.path.rsplit('/',1)[1]),study=get('view')=='study')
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

