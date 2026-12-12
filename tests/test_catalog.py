import json, sqlite3, tempfile, threading, unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from contextlib import closing
from http.server import ThreadingHTTPServer
from scripts.catalog import Catalog, export, handler, base_entry, base_entries, example_rows, example_rows_many, example_query, _export
from scripts import chinese

class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.root=Path(self.tmp.name); self.master=self.root/'master.sqlite'
        with closing(sqlite3.connect(self.master)) as d:
            d.executescript('''CREATE TABLE metadata(key,value); INSERT INTO metadata VALUES('sha256','master'),('created','2026-01-01'); CREATE TABLE entries(ent_seq INTEGER PRIMARY KEY); INSERT INTO entries VALUES(1),(2); CREATE TABLE forms(ent_seq,ordinal,form); INSERT INTO forms VALUES(1,1,'甲'),(2,1,'甲乙'); CREATE TABLE readings(ent_seq,ordinal,reading); INSERT INTO readings VALUES(1,1,'こう'),(2,1,'こうおつ'); CREATE TABLE senses(ent_seq,sense_no); INSERT INTO senses VALUES(1,1),(2,1); CREATE TABLE glosses(ent_seq,sense_no,ordinal,lang,kind,text); INSERT INTO glosses VALUES(1,1,1,'eng',NULL,'first'),(2,1,1,'eng',NULL,'second'); CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value); INSERT INTO annotations VALUES(1,'sense',1,'pos','&n;'); CREATE TABLE search_pairs(ent_seq,form,reading,form_key,reading_key); INSERT INTO search_pairs VALUES(1,'甲','こう','甲','こう'),(1,'こう','こう','こう','こう'),(2,'甲乙','こうおつ','甲乙','こうおつ');'''); d.commit()
    def test_search_and_detail(self):
        c=Catalog(self.master); self.assertEqual([r['id'] for r in c.search('甲')],[1,2]); self.assertEqual([r['id'] for r in c.search('コウ')],[1]); self.assertEqual([r['id'] for r in c.search('甲','こうおつ')],[2]); self.assertEqual(c.detail(1)['senses'][0]['pos'],['n']); self.assertIsNone(c.detail(3))
    def test_pos_browse_search_and_export(self):
        c=Catalog(self.master)
        self.assertEqual([x['id'] for x in c.browse('all',pos='noun')['items']],[1])
        self.assertEqual([x['id'] for x in c.browse('こ',pos='other')['items']],[2])
        self.assertEqual([x['id'] for x in c.search('甲',pos='noun')],[1])
        self.assertEqual([x['id'] for x in c.search('甲',pos='other')],[2])
        self.assertEqual(c.browse('all',pos='verb')['total'],0)
        out=self.root/'pos-public';m=export(self.master,out)
        self.assertEqual(m['posCounts']['all'],2);self.assertEqual(m['posCounts']['noun'],1)
        self.assertEqual(json.loads((out/m['version']/'pos/noun.json').read_text())[0][:3],[1,'甲','こう'])
        with self.assertRaises(ValueError):c.browse('all',pos='../secret')
    def test_prefix_range_orders_exact_hits_before_filtered_limit(self):
        with closing(sqlite3.connect(self.master)) as db:
            db.execute('CREATE INDEX search_form ON search_pairs(form_key,reading_key)')
            db.executemany('INSERT INTO search_pairs VALUES(?,?,?,?,?)', [
                (5,'甲乙','こう','甲乙','こう'), (4,'甲','かぶと','甲','かぶと'),
                (3,'甲','こう','甲','こう'), (1,'甲','か','甲','か')])
            db.commit()
        catalog = Catalog(self.master)
        self.assertEqual([r['id'] for r in catalog.search('甲',limit=3)], [1,3,4])
        self.assertEqual([r['id'] for r in catalog.search('甲','コウ')], [1,3,5])
        self.assertEqual(catalog.search('甲',pos='other',limit=1)[0]['id'], 3)

    def test_sparse_filter_preserves_first_normalized_alias_and_empty_intersection(self):
        with closing(sqlite3.connect(self.master)) as db:
            db.execute('CREATE INDEX search_form ON search_pairs(form_key,reading_key)')
            db.executemany('INSERT INTO search_pairs VALUES(?,?,?,?,?)', [
                (1,'カミ','カミ','かみ','かみ'), (1,'かみ','かみ','かみ','かみ')])
            db.commit()
        catalog = Catalog(self.master)
        self.assertEqual(catalog.search('か',pos='noun'),catalog.search('か'))
        self.assertEqual(catalog.search('か',pos='noun')[0]['form'],'カミ')
        self.assertEqual(catalog.search('か',pos='verb'),[])

    def test_study_detail_skips_extra_databases_and_preserves_translations(self):
        catalog = Catalog(self.master)
        full = catalog.detail(1)
        sidecar = self.root / 'translations.sqlite'
        with closing(sqlite3.connect(sidecar)) as db:
            db.executescript(chinese.DDL)
            db.executescript('''INSERT INTO entry_links VALUES('a',1,'id');
              INSERT INTO translations VALUES('a',0,1,'aligned_candidate','[]','[{"text":"一"}]','{}','source_unreviewed');''')
            expected = chinese.lookup(db,1)['translations']
        catalog.paths = {'chinese':sidecar, 'examples':self.root/'nonexistent.sqlite'}
        self.assertEqual(catalog.detail(1,study=True), {**full,'translations':expected})

    def test_nearby_candidates_retain_pair_and_filters(self):
        c=Catalog(self.master)
        self.assertEqual(c.nearby('甲丙',pos='other'),[['甲乙',2,'甲乙','こうおつ','こうおつ','']])
        self.assertEqual(c.nearby('甲丙',reading='コウ'),[['甲',1,'甲','こう','こう','']])
        self.assertEqual(c.nearby('甲丙',level='N1'),[])
        self.assertEqual(c.nearby('甲'),[])
        self.assertEqual(c.nearby('甲'*65),[])
        with self.assertRaises(ValueError):c.nearby('甲丙',pos='unknown')

    def test_immutable_local_indices_reuse_and_thread_safety(self):
        pr=self.root/'priority.sqlite'
        with closing(sqlite3.connect(pr)) as db:
            db.executescript("CREATE TABLE metadata(key,value); INSERT INTO metadata VALUES('master_source_sha256','master'); CREATE TABLE level_records(resolved_ent_seq,level); INSERT INTO level_records VALUES(1,'N1'),(2,'N2');")
        c=Catalog(self.master,priority=pr);other=Catalog(self.master)
        with ThreadPoolExecutor(max_workers=8) as pool:
            memberships=list(pool.map(lambda _:c.pos_membership('noun'),range(32)))
        self.assertTrue(all(x is memberships[0] for x in memberships))
        self.assertIs(c.level_membership('N1'),c.level_membership('N1'))
        self.assertIsNot(c.kana_rows(),other.kana_rows())
        self.assertEqual([x['id'] for x in c.search('甲',level='N1',pos='noun')],[1])
        first=c.browse('all','N1',1,'noun');cached=c._last_browse
        self.assertEqual(c.browse('all','N1',2,'noun'),first)
        self.assertIs(c._last_browse,cached)
        self.assertEqual(c.browse('all','N2',1,'noun')['total'],0)
        self.assertNotEqual(c._last_browse[0],cached[0])
    def test_batched_base_entries_and_query_count(self):
        with closing(sqlite3.connect(self.master)) as db:
            db.executescript("""CREATE INDEX annotations_entry ON annotations(ent_seq,scope,ordinal);
              INSERT INTO senses VALUES(1,2);
              INSERT INTO glosses VALUES(1,1,2,'ger',NULL,'ignored'),(1,2,1,'jpn',NULL,'二');
              INSERT INTO annotations VALUES(1,'sense',1,'misc','a'),(1,'sense',1,'misc','b'),(1,'sense',2,'stagk','甲'),(1,'sense',2,'dial','c');
            """)
            expected=[base_entry(db,i) for i in (2,1)]
            sql=[];db.set_trace_callback(sql.append)
            actual=list(base_entries(db,(2,1)))
            db.set_trace_callback(None)
            self.assertEqual(actual,expected)
            self.assertEqual(len(sql),6)
            self.assertEqual(actual[1]['senses'][1]['pos'],['n'])
            self.assertEqual(actual[1]['senses'][0]['notes'],['a','b'])
            self.assertEqual(list(base_entries(db,())),[])
            for ids in ((1,1),('1',),tuple(range(513))):
                with self.assertRaises(ValueError):list(base_entries(db,ids))
    def test_batched_examples_ng_and_legacy(self):
        for legacy in (False,True):
            with closing(sqlite3.connect(':memory:')) as db:
                if legacy:
                    db.executescript("""CREATE TABLE examples(example_id INTEGER PRIMARY KEY,source_type,source_id,ja,en);
                      CREATE TABLE sense_examples(ent_seq,master_sense,ordinal,example_id,target,status);
                      INSERT INTO examples VALUES(1,'tat','1','甲','one'),(2,'tat','2','乙','two');
                      INSERT INTO sense_examples VALUES(1,1,1,1,'甲','aligned'),(1,1,2,2,'乙','aligned'),(2,1,1,2,'乙','ambiguous');""")
                else:
                    db.executescript("""CREATE TABLE examples(id INTEGER PRIMARY KEY,source_type,source_id,japanese,english);
                      CREATE TABLE sense_examples(ent_seq,master_sense,ordinal,example_id,ex_text,alignment);
                      INSERT INTO examples VALUES(1,'tat','1','甲','one'),(2,'tat','2','乙','two');
                      INSERT INTO sense_examples VALUES(1,1,1,1,'甲','aligned'),(1,1,2,2,'乙','aligned'),(2,1,1,2,'乙','ambiguous');""")
                sql=example_query(db);rows=example_rows_many(db,(1,2,3),sql)
                for eid in (1,2,3):self.assertEqual(rows.get(eid,[]),example_rows(db,eid,sql))
    def test_batched_chinese_deduplicates_notes_and_preserves_source_order(self):
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript(chinese.DDL)
            db.executescript("""INSERT INTO source_tables VALUES('t','license','db','credit');
              INSERT INTO entry_links VALUES('a',1,'id'),('b',1,'id'),('c',2,'id');
              CREATE INDEX entry_links_master ON entry_links(ent_seq);
              INSERT INTO translations VALUES('a',0,1,'aligned_candidate','[]','[{"text":"一"}]','{}','source_unreviewed'),
                ('a',1,2,'restricted_review','[]','[]','{}','source_unreviewed'),
                ('b',0,1,'aligned_candidate','[]','[{"text":"二"}]','{}','source_unreviewed');
              INSERT INTO notes VALUES(1,'t','key','zh-CN','{}','source_unreviewed');
              INSERT INTO note_links VALUES(1,0,'a',1,'id'),(1,1,'b',1,'id'),(1,2,'c',2,'id');
            """)
            got=chinese.lookup_many(db,(1,2,3))
            for eid in (1,2,3):
                direct=chinese.lookup(db,eid)
                self.assertEqual(got.get(eid,{'translations':[],'notes':[]}),{k:direct[k] for k in ('translations','notes')})
            self.assertEqual(len(got[1]['notes']),1)
    def test_parallel_indices_preserve_inherited_pos_and_all_file_bytes(self):
        with closing(sqlite3.connect(self.master)) as db:
            db.executescript("""INSERT INTO senses VALUES(1,2),(1,3),(2,2);
              INSERT INTO annotations VALUES(1,'sense',3,'pos','&adj-na;'),(1,'sense',3,'pos','&n;'),
                (1,'form',1,'pos','&v1;'),(2,'sense',2,'pos','&v1;');
              INSERT INTO readings VALUES(1,2,'きのえ');
              INSERT INTO search_pairs VALUES(1,'甲','きのえ','甲','きのえ');""")
            db.commit()
        serial=self.root/'serial';parallel=self.root/'parallel'
        a=export(self.master,serial);b=_export(self.master,parallel,index_workers=2)
        self.assertEqual(a,b)
        def contents(root):return {p.relative_to(root):p.read_bytes() for p in root.rglob('*') if p.is_file()}
        self.assertEqual(contents(serial),contents(parallel))
        self.assertEqual(b['posCounts']['noun'],1)
        self.assertEqual(b['posCounts']['adj-na'],1)
        self.assertEqual(b['posCounts']['verb'],1)
        self.assertEqual(b['kanaCounts']['き'],1)
    def test_parallel_index_worker_failure_does_not_publish(self):
        with closing(sqlite3.connect(self.master)) as db:
            db.execute("UPDATE search_pairs SET form_key=123 WHERE ent_seq=1");db.commit()
        out=self.root/'invalid-parallel'
        with self.assertRaises(TypeError):_export(self.master,out,index_workers=2)
        self.assertFalse(out.exists())
        self.assertFalse(list(self.root.glob('public-*')))
    def test_sidecar_mismatch(self):
        p=self.root/'wrong.sqlite'
        with closing(sqlite3.connect(p)) as d: d.executescript("CREATE TABLE metadata(key,value); INSERT INTO metadata VALUES('master_source_sha256','wrong');"); d.commit()
        with self.assertRaises(ValueError): Catalog(self.master,examples=p)
    def test_public_export_whitelist(self):
        out=self.root/'public'; r=export(self.master,out); self.assertEqual(r['entries'],2); self.assertEqual(r['sources'],['dictionary']); x=json.loads((out/r['version']/'entries/1.json').read_text()); self.assertEqual(x[0]['id'],1); self.assertNotIn('examEvidence',x[0]); self.assertNotIn('priority',x[0]); self.assertNotIn('frequencies',x[0]); self.assertFalse(any(p.suffix=='.sqlite' for p in out.rglob('*')))
        with self.assertRaises(FileExistsError): export(self.master,out)
    def test_http_private_boundary(self):
        dist=self.root/'dist'; dist.mkdir(); (dist/'index.html').write_text('ok'); (dist/'leak').symlink_to(self.master)
        with ThreadingHTTPServer(('127.0.0.1',0),handler(Catalog(self.master),dist)) as s:
            t=threading.Thread(target=s.serve_forever,daemon=True); t.start(); base=f'http://127.0.0.1:{s.server_port}'
            try:
                with urlopen(base+'/api/entry/1') as r: self.assertEqual(json.load(r)['id'],1); self.assertIsNone(r.headers.get('Access-Control-Allow-Origin'))
                with urlopen(base+'/api/entry/1?view=study') as r:
                    self.assertEqual(json.load(r),Catalog(self.master).detail(1,study=True))
                for path,host,status in [('/api/entry/1','evil.example',403),('/leak',None,404),('/api/entry/9',None,404)]:
                    req=Request(base+path,headers={'Host':host} if host else {})
                    with self.assertRaises(HTTPError) as cm: urlopen(req)
                    self.assertEqual(cm.exception.code,status)
            finally: s.shutdown(); t.join()

if __name__=='__main__': unittest.main()
