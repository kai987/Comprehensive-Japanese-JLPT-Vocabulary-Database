import json, sqlite3, tempfile, unittest
from contextlib import closing
from pathlib import Path
from scripts import chinese as c, exams as e

class ChineseTests(unittest.TestCase):
    def test_conservative_alignment(self):
        sig=((('', 'test'),),('noun',),(),()); other=((('', 'other'),),('noun',),(),())
        self.assertEqual(c.align(sig,{sig:[(3,False)]}),('aligned_candidate',3,[3]))
        self.assertEqual(c.align(sig,{sig:[(3,True)]}),('restricted_review',None,[3]))
        self.assertEqual(c.align(sig,{sig:[(1,False),(3,False)]}),('ambiguous',None,[1,3]))
        self.assertEqual(c.align(sig,{other:[(1,False)]}),('unmatched',None,[]))
    def test_effective_pos_and_language(self):
        s={'glosses':[{'lang':'eng','text':'test','gloss_type':None},{'lang':'zho','text':'测试'}],'pos':[],'misc':['x'],'field':[]}
        sig,pos=c.source_signature(s,['noun']); self.assertEqual(sig,((('', 'test'),),('noun',),(),('x',))); self.assertEqual(pos,['noun'])
    def test_signature_tags_and_json_encoder_equivalence(self):
        data={'pos':['noun','noun','verb'],'field':['b','a','a'],'misc':['x','x'],
              'glosses':[{'lang':'eng','text':'same','gloss_type':None},{'lang':'eng','text':'same'},{'lang':'ger','text':'anders'}]}
        signature,pos=c.source_signature(data,[])
        self.assertEqual(signature,((('','same'),('','same')),('noun','verb'),('a','b'),('x',)))
        self.assertEqual(pos,data['pos'])
        annotations=[(1,'pos','noun'),(1,'pos','verb'),(1,'pos','noun'),(1,'field','a'),(1,'field','b'),(1,'misc','x'),(1,'stagk','漢字')]
        gloss=[(1,None,'same'),(1,None,'same'),(2,None,'next')]
        actual=c.signatures_from_rows(annotations,gloss,[(1,),(2,)],{})
        self.assertEqual(actual[signature],[(1,True)])
        self.assertEqual(actual[((('','next'),),('noun','verb'),(),())],[(2,False)])
        for item in (data,[],[1,2],{'𠮷':{'b':None,'a':['漢字','\n',True,1.2]}}):
            self.assertEqual(c.js(item),json.dumps(item,ensure_ascii=False,sort_keys=True))
        self.assertLessEqual(c.canonical_tags.cache_info().currsize,4096)
    def test_batch_signatures_match_single_queries(self):
        with closing(sqlite3.connect(':memory:')) as m:
            m.executescript("""CREATE TABLE search_pairs(ent_seq,form,reading);
              INSERT INTO search_pairs VALUES(1,'甲','こう'),(2,'乙','おつ');
              CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value);
              INSERT INTO annotations VALUES(1,'sense',1,'pos','&n;'),(1,'sense',2,'stagk','甲'),(2,'sense',1,'field','&f;');
              CREATE TABLE senses(ent_seq,sense_no);
              INSERT INTO senses VALUES(1,2),(1,1),(2,1);
              CREATE TABLE glosses(ent_seq,sense_no,kind,text,lang);
              INSERT INTO glosses VALUES(1,2,NULL,'two','eng'),(1,1,NULL,'one','eng'),(2,1,NULL,'other','eng'),(1,1,NULL,'一','zho');""")
            codes={'&n;':'noun','&f;':'field'}
            pairs,anns,gloss,senses=c.master_batch(m,(1,2,99),codes)
            for eid in (1,2,99):
                self.assertEqual(c.signatures_from_rows(anns.get(eid,()),gloss.get(eid,()),senses.get(eid,()),codes),c.master_signatures(m,eid,codes))
                data={'kanji':[{'text':'甲'}],'kana':[{'text':'こう'}]}
                self.assertEqual(c.identity_from_pairs(eid,data,pairs.get(eid,())),c.identity(m,str(eid),data))
    def test_import_batches_preserve_alignment_and_row_order(self):
        with closing(sqlite3.connect(':memory:')) as m, closing(sqlite3.connect(':memory:')) as t:
            m.executescript("""CREATE TABLE search_pairs(ent_seq,form,reading);
              CREATE TABLE entity_codes(code,description);
              INSERT INTO entity_codes VALUES('n','noun');
              CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value);
              CREATE TABLE senses(ent_seq,sense_no);
              CREATE TABLE glosses(ent_seq,sense_no,kind,text,lang);""")
            t.executescript('CREATE TABLE entries(id TEXT,data); CREATE TABLE zh_defs(entry_id TEXT,locale,data);')
            for eid in range(1,270):
                form='語'+str(eid);reading='ご'+str(eid)
                if eid!=9:
                    m.execute('INSERT INTO search_pairs VALUES(?,?,?)',(eid,form,reading))
                    m.execute('INSERT INTO senses VALUES(?,1)',(eid,))
                    m.execute("INSERT INTO annotations VALUES(?,'sense',1,'pos','&n;')",(eid,))
                    m.execute("INSERT INTO glosses VALUES(?,1,NULL,'word','eng')",(eid,))
                data={'id':str(eid),'kanji':[{'text':form}],'kana':[{'text':reading if eid!=10 else 'べつ'}],
                      'senses':[{'pos':['noun'],'glosses':[{'lang':'eng','text':'word'}]}]}
                tr={'senses':{'0':{'glosses':[{'text':'词' if eid!=11 else ''}]}}}
                t.execute('INSERT INTO entries VALUES(?,?)',(str(eid),json.dumps(data)))
                t.execute("INSERT INTO zh_defs VALUES(?,'zh-CN',?)",(str(eid),json.dumps(tr)))
            results=[]
            for size in (1,17,256):
                with closing(sqlite3.connect(':memory:')) as db:
                    db.execute('PRAGMA foreign_keys=ON');db.executescript(c.DDL)
                    report=c.import_translations(db,m,t,batch_entries=size)
                    results.append((report,list(db.execute('SELECT * FROM entry_links ORDER BY rowid')),list(db.execute('SELECT * FROM translations ORDER BY rowid'))))
                    self.assertEqual(report[2],{'aligned_candidate':266,'missing_entry':1,'identity_conflict':1,'empty_translation':1})
            self.assertEqual(results[0],results[1]);self.assertEqual(results[0],results[2])
    def test_integration_provenance_and_snapshot(self):
        with tempfile.TemporaryDirectory() as tmp:
            r=Path(tmp); m=r/'m.sqlite'; t=r/'t.sqlite'; x=r/'e.sqlite'; o=r/'o.sqlite'
            with closing(sqlite3.connect(m)) as db:
                db.executescript("CREATE TABLE metadata(key,value); INSERT INTO metadata VALUES('sha256','master'); CREATE TABLE search_pairs(ent_seq,form,reading,form_key,reading_key); INSERT INTO search_pairs VALUES(1,'甲','こう','甲','こう'); CREATE TABLE entity_codes(code,description); INSERT INTO entity_codes VALUES('n','noun'); CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value); INSERT INTO annotations VALUES(1,'sense',1,'pos','&n;'),(1,'sense',3,'stagk','甲'); CREATE TABLE senses(ent_seq,sense_no); INSERT INTO senses VALUES(1,1),(1,2),(1,3); CREATE TABLE glosses(ent_seq,sense_no,kind,text,lang); INSERT INTO glosses VALUES(1,1,NULL,'one','eng'),(1,2,NULL,'un','fre'),(1,3,NULL,'two','eng');")
            with closing(sqlite3.connect(t)) as db:
                db.executescript("CREATE TABLE table_licenses(table_name,license,source_db,attribution); CREATE TABLE entries(id,data); CREATE TABLE zh_defs(entry_id,locale,data); CREATE TABLE cn_contrast(cn,summary,items,pitfall,pitfall_tokens,locale);")
                for table in ('entries','zh_defs',*c.NOTE_TABLES): db.execute('INSERT INTO table_licenses VALUES(?,?,?,?)',(table,'test license','test db','test attribution'))
                for table in c.NOTE_TABLES[:-1]: db.execute(f'CREATE TABLE {table}(entry_id,locale,data)')
                source={'id':'1','kanji':[{'text':'甲'}],'kana':[{'text':'こう'}],'senses':[{'pos':['noun'],'glosses':[{'lang':'eng','text':'one'}]},{'pos':['noun'],'glosses':[{'lang':'eng','text':'two'}]}]}
                db.execute('INSERT INTO entries VALUES(?,?)',('1',json.dumps(source))); db.execute('INSERT INTO zh_defs VALUES(?,?,?)',('1','zh-CN',json.dumps({'senses':{'0':{'glosses':[{'text':'一'}],'examples':{'0':'未经关联的译文'}},'1':{'glosses':[{'text':'二'}]}}})))
                db.execute("INSERT INTO zh_variant_note VALUES('1','zh-CN','{}')"); db.execute('INSERT INTO cn_contrast VALUES(?,?,?,?,?,?)',('测试','test',json.dumps([{'entry_id':'1','ja':'甲','reading':'こう'},{'entry_id':'1','ja':'乙','reading':'おつ'}]),None,None,'zh-CN')); db.commit()
            with closing(sqlite3.connect(x)) as db:
                db.executescript(e.DDL); db.execute("INSERT INTO metadata VALUES('master_source_sha256','master')"); db.execute("INSERT INTO words VALUES('w','甲','こう','名词','否',1,1,1,'{}')"); db.execute("INSERT INTO candidates VALUES('w',1)"); db.commit()
            report=c.build(m,t,x,o); self.assertEqual(report['sense_statuses'],{'aligned_candidate':1,'restricted_review':1}); self.assertEqual(report['sample']['unique_with_translation'],1)
            with closing(c.ro(o)) as db:
                data=c.lookup(db,1); self.assertEqual(len(data['translations']),1); self.assertEqual(data['translations'][0]['glosses'],[{'text':'一'}]); self.assertNotIn('examples',data['translations'][0]); self.assertEqual(data['translations'][0]['review_status'],'source_unreviewed'); self.assertEqual(db.execute("SELECT count(*) FROM note_links WHERE ent_seq IS NULL").fetchone()[0],1); self.assertEqual(db.execute('SELECT count(*) FROM source_tables').fetchone()[0],6)
            before=c.digest(o)
            with closing(sqlite3.connect(x)) as db: db.execute("UPDATE metadata SET value='different'"); db.commit()
            with self.assertRaises(ValueError): c.build(m,t,x,o,True)
            self.assertEqual(before,c.digest(o))

if __name__=='__main__': unittest.main()
