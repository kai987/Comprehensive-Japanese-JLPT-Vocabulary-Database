import json, sqlite3, tempfile, threading, unittest
from pathlib import Path
from urllib.request import urlopen, Request
from urllib.error import HTTPError
from contextlib import closing
from http.server import ThreadingHTTPServer
from scripts.catalog import Catalog, export, handler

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
                for path,host,status in [('/api/entry/1','evil.example',403),('/leak',None,404),('/api/entry/9',None,404)]:
                    req=Request(base+path,headers={'Host':host} if host else {})
                    with self.assertRaises(HTTPError) as cm: urlopen(req)
                    self.assertEqual(cm.exception.code,status)
            finally: s.shutdown(); t.join()

if __name__=='__main__': unittest.main()
