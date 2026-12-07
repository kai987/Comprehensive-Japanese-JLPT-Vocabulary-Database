import json,sqlite3,tempfile,unittest,unicodedata
from pathlib import Path
from contextlib import closing
from scripts.kana_index import GROUPS,group_for,collect_kana,paginate,shard_name,reading_order,hira,fold,SMALL
from collections import defaultdict
from scripts.catalog import Catalog,export

class KanaTests(unittest.TestCase):
    def test_groups(self):
        self.assertEqual(len(GROUPS),47)
        for reading,group in [('あいまい','あ'),('がんばる','か'),('パンダ','は'),('ｷｬﾝﾌﾟ','き'),('ゃ','や'),('ヴァイオリン','う'),('ヷ','わ'),('ゑ','え'),('ん','ん'),('3D','other')]:
            self.assertEqual(group_for(reading),group)
    def test_pairs_sort_and_multireadings(self):
        rows=[(1,'曖昧','あいまい'),(1,'あいまい','あいまい'),(2,'頑張る','がんばる'),(3,'紙','かみ'),(4,'カメラ','カメラ'),(4,'かめら','カメラ'),(5,'生','なま'),(5,'生','せい'),(6,'３Ｄ','3D')]
        index=collect_kana(reversed(rows))
        self.assertEqual(index['あ'],[(1,'曖昧','あいまい')])
        self.assertEqual([x[0] for x in index['か']],[3,4,2])
        self.assertEqual(index['な'],[(5,'生','なま')]);self.assertEqual(index['せ'],[(5,'生','せい')])
        self.assertEqual(index['other'],[(6,'３Ｄ','3D')])
    def test_cached_normalization_matches_original_selection(self):
        readings=['がんばる','カメラ','ｶﾒﾗ','かめら','ヷ','ゃ','ゑ','𠮷','3D','あ','ん','', 'は\u3099','パンダ']
        rows=[(i%37,f,r) for i in range(350) for r in readings for f in (r,'語'+str(i),'カメラ')]
        selected=defaultdict(dict)
        for eid,form,reading in rows:
            if not reading:continue
            group=group_for(reading);pref=(*reading_order(reading),hira(form)==hira(reading),form,reading)
            old=selected[group].get(eid)
            if old is None or pref<old[0]:selected[group][eid]=(pref,(eid,form,reading))
        expected={g:[pair for _,pair in sorted(selected[g].values(),key=lambda x:(*x[0],x[1][0]))] for g in GROUPS}
        self.assertEqual(collect_kana(rows),expected)
    def test_translate_normalization_matches_previous_algorithm(self):
        inputs=[chr(i) for i in range(0x3000,0x3100)]+[chr(i) for i in range(0xff00,0xffa0)]
        inputs+=[' ｶﾞｯｺｳ ','は\u3099','ヴヷヶ','𠮷','\u3099あ','ヷ゙','3D']
        for s in inputs:
            expected=''.join(chr(ord(ch)-96) if 'ァ'<=ch<='ヶ' else ch for ch in unicodedata.normalize('NFD',unicodedata.normalize('NFKC',s.strip())))
            folded=''.join(ch for ch in expected if ch not in ('\u3099','\u309a')).translate(SMALL)
            self.assertEqual(hira(s),expected)
            self.assertEqual(fold(s),folded)
            self.assertEqual(reading_order(s),(folded,unicodedata.normalize('NFC',expected)))
    def test_pagination(self):
        rows=[(i,'あ','あ') for i in range(125)]
        self.assertEqual(len(paginate(rows,1)['items']),60)
        self.assertEqual(paginate(rows,2)['items'][0]['id'],60)
        self.assertEqual(paginate(rows,999)['page'],3)
        self.assertEqual(len(paginate(rows,3)['items']),5)
        self.assertEqual(paginate([],2)['page'],1)
    def test_local_and_public_same_index(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p=root/'m.sqlite';l=root/'p.sqlite'
            with closing(sqlite3.connect(p)) as db:
                db.executescript("""CREATE TABLE metadata(key,value);INSERT INTO metadata VALUES('sha256','master'),('created','2026-12-07');CREATE TABLE entries(ent_seq INTEGER PRIMARY KEY);INSERT INTO entries VALUES(1),(2);CREATE TABLE forms(ent_seq,ordinal,form);INSERT INTO forms VALUES(1,1,'紙'),(2,1,'頑張る');CREATE TABLE readings(ent_seq,ordinal,reading);INSERT INTO readings VALUES(1,1,'かみ'),(2,1,'がんばる');CREATE TABLE senses(ent_seq,sense_no);INSERT INTO senses VALUES(1,1),(2,1);CREATE TABLE glosses(ent_seq,sense_no,ordinal,lang,kind,text);CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value);CREATE TABLE search_pairs(ent_seq,form,reading,form_key,reading_key);INSERT INTO search_pairs VALUES(1,'紙','かみ','紙','かみ'),(1,'かみ','かみ','かみ','かみ'),(2,'頑張る','がんばる','頑張る','がんばる');""");db.commit()
            with closing(sqlite3.connect(l)) as db:
                db.executescript("""CREATE TABLE metadata(key,value);INSERT INTO metadata VALUES('master_source_sha256','master');CREATE TABLE level_records(resolved_ent_seq,level);INSERT INTO level_records VALUES(2,'N1');""");db.commit()
            c=Catalog(p,priority=l);self.assertEqual([r['id'] for r in c.browse('か')['items']],[1,2])
            self.assertEqual([r['id'] for r in c.browse('か','N1')['items']],[2]);self.assertEqual(c.browse('あ')['total'],0)
            out=root/'public';m=export(p,out);self.assertTrue(m['kanaIndex']);self.assertEqual(m['kanaCounts']['か'],2)
            rows=json.loads((out/m['version']/'kana'/shard_name('か')).read_text());self.assertEqual([r[:3] for r in rows],[[1,'紙','かみ'],[2,'頑張る','がんばる']])
            self.assertEqual(len(list((out/m['version']/'kana').glob('*.json'))),47)
            with self.assertRaises(ValueError):c.browse('../secret')
