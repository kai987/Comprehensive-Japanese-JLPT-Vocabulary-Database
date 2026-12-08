import copy
import hashlib
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from benchmarks.chinese_matching_audit import (
    MatchingAudit,CURRENT,LEGACY,NOUN,ADVERB,current_candidates,legacy_candidates,
    compatible_metadata,normalized_signature,notes_tuple,encode,
)
from benchmarks.chinese_correction_audit import CorrectionAudit,file_info
from scripts import chinese
from scripts import chinese_sense_match as production_matcher


def sig(*texts,pos=(NOUN,),field=(),misc=(),kind=''):
    return (tuple((kind,text) for text in texts),tuple(pos),tuple(field),tuple(misc))


def source(*texts,notes=None,unknown=False,**kwargs):
    return {'raw':{'notes':notes,**({'unknown':['present']} if unknown else {})},'signature':sig(*texts,**kwargs)}


def target(number,*texts,notes=None,dialect=(),restrictions=(),**kwargs):
    return {'number':number,'signature':sig(*texts,**kwargs),'notes':notes,
            'dialect':list(dialect),'restrictions':list(restrictions)}


class PolicyBoundaryTests(unittest.TestCase):
    def propose(self,sources,targets,previous=None,entry=None,pairs=()):
        return current_candidates(entry or {},sources,targets,previous or {i:('unmatched',None) for i in range(len(sources))},pairs)

    def test_text_and_gloss_type_are_not_semantically_folded(self):
        self.assertEqual(normalized_signature(sig(' cafe\u0301  word '))[0],(('', 'café word'),))
        for s,t in ((source('US'),target(1,'us')),(source('not good'),target(1,'good')),
                    (source('word',kind='lit'),target(1,'word',kind='fig')),
                    (source('word',pos=()),target(1,'word',pos=()))):
            with self.subTest(s=s,t=t):self.assertEqual(self.propose([s],[t]),{})

    def test_metadata_drift_is_limited_to_supported_modifiers(self):
        optional="nouns which may take the genitive case particle 'no'"
        self.assertTrue(compatible_metadata(sig('word',pos=(NOUN,optional)),sig('word')))
        self.assertTrue(compatible_metadata(sig('word',misc=('word usually written using kana alone',)),sig('word')))
        self.assertTrue(compatible_metadata(sig('word',misc=('onomatopoeic or mimetic word',)),sig('word')))
        self.assertFalse(compatible_metadata(sig('word',pos=('verb',optional)),sig('word',pos=('verb',))))
        self.assertFalse(compatible_metadata(sig('word',pos=(optional,),misc=('word usually written using kana alone',)),sig('word',pos=(optional,))))
        for changed in (sig('word',misc=('colloquial',)),sig('word',misc=('archaic',)),sig('word',field=('medicine',))):
            self.assertFalse(compatible_metadata(sig('word'),changed))
        self.assertEqual(self.propose([source('word',misc=('colloquial',))],[target(1,'word')]),{})

    def test_below_threshold_competitors_still_block_the_forward_winner(self):
        sources=[source('a','b','c')]
        targets=[target(1,'a','b','d'),target(2,'a','b','x','y','z')]
        self.assertEqual(legacy_candidates(sources,targets,{0:('unmatched',None)})[0]['sense'],1)
        self.assertEqual(self.propose(sources,targets),{})

    def test_reverse_competition_includes_ineligible_sources(self):
        sources=[source('a','b','c'),source('a','b','d','e',unknown=True)]
        targets=[target(1,'a','b','d')]
        self.assertIn(0,legacy_candidates(sources,targets,{0:('unmatched',None),1:('unmatched',None)}))
        self.assertEqual(self.propose(sources,targets),{})

    def test_split_and_merge_scope_blocks_otherwise_clear_winners(self):
        self.assertEqual(self.propose([source('a','b','c')],
            [target(1,'a','b'),target(2,'c','u','v','w','x','y')]),{})
        self.assertEqual(self.propose([source('a','b'),source('d','x')],
            [target(1,'a','b','d')]),{})

    def test_one_gloss_subset_requires_single_sense_on_both_sides(self):
        self.assertEqual(self.propose([source('word')],[target(1,'word','term')])[0]['method'],'gloss_subset_review')
        self.assertEqual(self.propose([source('word'),source('other')],
            [target(1,'word','term'),target(2,'other')],{0:('unmatched',None),1:('aligned_candidate',2)}),{})
        self.assertEqual(self.propose([source('word')],[target(1,'word','term'),target(2,'other')]),{})

    def test_notes_disambiguation_requires_complete_unique_bipartite_notes(self):
        sources=[source('hey',notes='  scold '),source('hey',notes=['call'])]
        targets=[target(1,'hey',notes=['scold']),target(2,'hey',notes=['call'])]
        previous={0:('ambiguous',None),1:('ambiguous',None)}
        self.assertEqual(self.propose(sources,targets,previous),{
            0:{'sense':1,'method':'notes_equal','sharedGlosses':['hey'],'sharedNotes':['scold']},
            1:{'sense':2,'method':'notes_equal','sharedGlosses':['hey'],'sharedNotes':['call']}})
        for change in ('missing_note','duplicate_source_note','dialect','invalid_note'):
            s=copy.deepcopy(sources);t=copy.deepcopy(targets)
            if change=='missing_note':t[1]['notes']=None
            elif change=='duplicate_source_note':s[1]['raw']['notes']='scold'
            elif change=='dialect':t[1]['dialect']=['Kansai-ben']
            else:s[1]['raw']['notes']={'text':'call'}
            with self.subTest(change=change):self.assertEqual(self.propose(s,t,previous),{})
        self.assertIsNone(notes_tuple(['valid',False]))

    def test_restrictions_need_actual_source_and_master_combinations(self):
        entry={'kanji':[{'text':'甲'},{'text':'乙'}],'kana':[{'text':'こう','restricted_to':['甲']},{'text':'おつ','restricted_to':['乙']}]}
        restrictions=[{'type':'stagk','value':'甲'},{'type':'stagr','value':'こう'}]
        sources=[source('word')];targets=[target(1,'word',restrictions=restrictions)]
        expected={'sense':1,'method':'restricted_exact','sharedGlosses':['word'],'restrictions':restrictions,
                  'sourcePairs':[{'form':'甲','reading':'こう'}]}
        self.assertEqual(self.propose(sources,targets,{0:('restricted_review',None)},entry,[('甲','こう'),('乙','おつ')]),{0:expected})
        targets[0]['restrictions'][1]['value']='おつ'
        self.assertEqual(self.propose(sources,targets,{0:('restricted_review',None)},entry,[('甲','こう'),('甲','おつ')]),{})
        targets[0]['restrictions']=[{'type':'stagk','value':'丙'}]
        self.assertEqual(self.propose(sources,targets,{0:('restricted_review',None)},entry,[('丙','こう')]),{})

    def test_notes_equal_keeps_compatible_non_output_competitors(self):
        optional="nouns which may take the genitive case particle 'no'"
        sources=[source('hey',notes='scold'),source('hey',notes='call'),source('hey',notes='scold',pos=(NOUN,optional))]
        targets=[target(1,'hey',notes=['scold']),target(2,'hey',notes=['call'])]
        previous={0:('ambiguous',None),1:('ambiguous',None),2:('unmatched',None)}
        self.assertEqual(self.propose(sources,targets,previous),{
            1:{'sense':2,'method':'notes_equal','sharedGlosses':['hey'],'sharedNotes':['call']}})
        sources[2]['raw']['notes']=None
        self.assertEqual(self.propose(sources,targets,previous),{})
        sources=sources[:2];previous={0:('ambiguous',None),1:('ambiguous',None)}
        targets.append(target(3,'hey',notes=['scold'],pos=(NOUN,optional)))
        self.assertEqual(self.propose(sources,targets,previous),{
            1:{'sense':2,'method':'notes_equal','sharedGlosses':['hey'],'sharedNotes':['call']}})

    def test_context_and_occupied_targets_do_not_become_automatic_candidates(self):
        for targets in ([target(1,'word',notes='specific use')],[target(1,'word',dialect=['Kansai-ben'])]):
            self.assertEqual(self.propose([source('word')],targets),{})
        self.assertEqual(self.propose([source('a','b','c'),source('other')],[target(1,'a','b','d')],
            {0:('unmatched',None),1:('aligned_candidate',1)}),{})


class CompleteAuditTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name);self.master=self.root/'master.sqlite';self.source=self.root/'source.sqlite';self.sidecar=self.root/'chinese.sqlite'
        m=sqlite3.connect(self.master);t=sqlite3.connect(self.source);z=sqlite3.connect(self.sidecar)
        self.addCleanup(m.close);self.addCleanup(t.close);self.addCleanup(z.close)
        m.executescript('CREATE TABLE search_pairs(ent_seq,form,reading);CREATE TABLE entity_codes(code,description);CREATE TABLE annotations(ent_seq,scope,ordinal,tag,value);CREATE TABLE senses(ent_seq,sense_no);CREATE TABLE glosses(ent_seq,sense_no,kind,text,lang);')
        m.executemany('INSERT INTO entity_codes VALUES(?,?)',[('n',NOUN),('uk','word usually written using kana alone')])
        t.executescript('CREATE TABLE entries(id TEXT PRIMARY KEY,data);CREATE TABLE zh_defs(entry_id,locale,data);')
        self.entries={}
        def add(eid,source_specs,target_specs):
            entry={'id':str(eid),'kanji':[{'text':f'語{eid}'}],'kana':[{'text':f'ご{eid}'}],'senses':[]}
            for words,notes,misc in source_specs:
                entry['senses'].append({'pos':[NOUN],'glosses':[{'lang':'eng','text':word} for word in words],'notes':notes,'misc':misc})
            self.entries[eid]=entry
            translated={'senses':{str(i):{'glosses':[{'text':f'中文{eid}/{i}'}]} for i in range(len(source_specs))}}
            t.execute('INSERT INTO entries VALUES(?,?)',(str(eid),json.dumps(entry)))
            t.execute("INSERT INTO zh_defs VALUES(?,'zh-CN',?)",(str(eid),json.dumps(translated)))
            m.execute('INSERT INTO search_pairs VALUES(?,?,?)',(eid,f'語{eid}',f'ご{eid}'))
            for number,(words,notes,restricted) in enumerate(target_specs,1):
                m.execute('INSERT INTO senses VALUES(?,?)',(eid,number));m.execute("INSERT INTO annotations VALUES(?,'sense',?,'pos','&n;')",(eid,number))
                for word in words:m.execute("INSERT INTO glosses VALUES(?,?,NULL,?,'eng')",(eid,number,word))
                if notes:m.execute("INSERT INTO annotations VALUES(?,'sense',?,'s_inf',?)",(eid,number,notes))
                if restricted:m.execute("INSERT INTO annotations VALUES(?,'sense',?,'stagk',?)",(eid,number,f'語{eid}'))
        add(1,[(('word',),None,[])],[(('word','term'),None,False)])
        add(2,[(('a','b','c'),None,[])],[(('a','b','d'),None,False)])
        add(3,[(('word',),None,[])],[(('word',),None,True)])
        add(4,[(('hey',),'scold',[]),(('hey',),'call',[])],[(('hey',),'scold',False),(('hey',),'call',False)])
        add(5,[(('a  b',),None,[])],[(('a b',),None,False)])
        add(6,[(('word',),None,['word usually written using kana alone'])],[(('word',),None,False)])
        m.commit();t.commit();z.executescript(chinese.DDL);chinese.import_translations(z,m,t,correction_rows=[]);z.commit()
        self.base=[]
        for eid in range(1,7):
            refs=[]
            for no,status,gloss in z.execute('SELECT source_sense,status,glosses_json FROM translations WHERE source_id=? ORDER BY source_sense',(str(eid),)):
                refs.append({'sourceSense':no,'status':status,'glosses':[g['text'] for g in json.loads(gloss)]})
            self.base.append({'id':eid,'references':refs})
        self.expected={
            (1,0):{'sense':1,'method':'gloss_subset_review','sharedGlosses':['word']},
            (2,0):{'sense':1,'method':'overlap_review','sharedGlosses':['a','b']},
            (3,0):{'sense':1,'method':'restricted_exact','sharedGlosses':['word'],
                   'restrictions':[{'type':'stagk','value':'語3'}],'sourcePairs':[{'form':'語3','reading':'ご3'}]},
            (4,0):{'sense':1,'method':'notes_equal','sharedGlosses':['hey'],'sharedNotes':['scold']},
            (4,1):{'sense':2,'method':'notes_equal','sharedGlosses':['hey'],'sharedNotes':['call']},
            (5,0):{'sense':1,'method':'normalized_equal','sharedGlosses':['a b']},
            (6,0):{'sense':1,'method':'metadata_review','sharedGlosses':['word']}}
        self.current=self.with_candidates(self.expected)
        self.legacy=self.with_candidates({key:self.expected[key] for key in ((2,0),(5,0))})

    def with_candidates(self,candidates):
        result=copy.deepcopy(self.base)
        for row in result:
            for ref in row['references']:
                if (key:=(row['id'],ref['sourceSense'])) in candidates:ref['candidate']=copy.deepcopy(candidates[key])
        return result

    def auditor(self,policy=CURRENT):return MatchingAudit(self.master,self.source,self.sidecar,policy)

    def test_full_expected_set_is_rebuilt_without_production_matcher(self):
        with patch.object(production_matcher,'proposals',side_effect=AssertionError('production matcher must not run')):
            audit=self.auditor();proof=audit.verify(self.current,7)
            self.assertEqual(proof['count'],7);self.assertEqual(proof['legacy_count'],2)
            self.assertEqual(audit.restore_candidates(self.current),self.legacy)
            self.assertEqual(self.auditor(LEGACY).verify(self.legacy,2)['changes'],[])
        self.assertEqual(self.current,self.with_candidates(self.expected))

    def test_same_count_wrong_candidates_and_incomplete_sets_fail(self):
        for mutation in ('target','bool_target','method','gloss','unknown_field','restriction','notes','missing_candidate','missing_reference','duplicate_reference','wrong_count'):
            rows=copy.deepcopy(self.current);count=7
            if mutation=='target':rows[0]['references'][0]['candidate']['sense']=99
            elif mutation=='bool_target':rows[0]['references'][0]['candidate']['sense']=True
            elif mutation=='method':rows[0]['references'][0]['candidate']['method']='normalized_equal'
            elif mutation=='gloss':rows[0]['references'][0]['candidate']['sharedGlosses']=['other']
            elif mutation=='unknown_field':rows[0]['references'][0]['candidate']['confidence']=1
            elif mutation=='restriction':rows[2]['references'][0]['candidate']['sourcePairs'][0]['reading']='wrong'
            elif mutation=='notes':rows[3]['references'][0]['candidate']['sharedNotes']=['call']
            elif mutation=='missing_candidate':del rows[0]['references'][0]['candidate']
            elif mutation=='missing_reference':rows.pop()
            elif mutation=='duplicate_reference':rows.append(copy.deepcopy(rows[0]))
            else:count=8
            with self.subTest(mutation=mutation),self.assertRaises(ValueError):self.auditor().verify(rows,count)

    def test_normalization_cannot_hide_unrelated_reference_changes(self):
        audit=self.auditor();audit.verify(self.current,7)
        for field,value in (('glosses',['not approved']),('reviewStatus','reviewed'),('extra','unexpected')):
            rows=copy.deepcopy(self.current);rows[0]['references'][0][field]=value
            restored=audit.restore_candidates(rows)
            self.assertNotEqual(encode(restored),encode(self.legacy))
            self.assertEqual(restored[0]['references'][0][field],value)
        with self.assertRaises(ValueError):self.auditor().restore_candidates(self.current)

    def test_sidecar_exact_state_must_still_match_raw_sources(self):
        with sqlite3.connect(self.sidecar) as db:
            db.execute("UPDATE translations SET master_sense=1,status='aligned_candidate' WHERE source_id='4' AND source_sense=0")
        with self.assertRaises(ValueError):self.auditor()

    def test_candidate_and_correction_reversals_compose_without_changing_real_files(self):
        original={'glosses':[{'text':'中文1/0'}]};entry=self.entries[1]
        payload={'id':1,'sourceSense':0,'kanji':entry['kanji'],'kana':entry['kana'],
                 'sense':entry['senses'][0],'translation':original}
        record={'id':1,'sourceSense':0,'sourceHash':hashlib.sha256(encode(payload,sort_keys=True)).hexdigest(),
                'glosses':['登记修订'],'reason':'test correction','method':'ai_assisted','reviewStatus':'unreviewed'}
        registry=self.root/'corrections.json';registry.write_bytes(encode([record]))
        self.sidecar=self.root/'corrected.sqlite'
        with sqlite3.connect(self.sidecar) as z,sqlite3.connect(self.master) as m,sqlite3.connect(self.source) as t:
            z.executescript(chinese.DDL);chinese.import_translations(z,m,t,correction_rows=[record]);z.commit()
            corrections=CorrectionAudit(self.source,registry)
            restored_glosses,_=corrections.verify_sidecar(z,lambda db:db.execute("SELECT glosses_json,review_status FROM translations WHERE source_id='1'").fetchone())
            self.assertEqual(restored_glosses,(json.dumps(original['glosses'],ensure_ascii=False,sort_keys=True),'source_unreviewed'))
        rows=copy.deepcopy(self.current);rows[0]['references'][0].update(glosses=['登记修订'],reviewStatus='ai_revised_unreviewed')
        audit=self.auditor();audit.verify(rows,7)
        public=self.root/'public';(public/'v').mkdir(parents=True)
        (public/'manifest.json').write_bytes(encode({'version':'v'}))
        path=public/'v'/'chinese-references.json';path.write_bytes(encode(rows));actual=path.read_bytes()
        corrections.normalize_public(public,{'v/chinese-references.json':file_info(path)})
        restored=audit.restore_candidates(corrections.normalized_references)
        self.assertEqual(encode(restored),encode(self.legacy))
        self.assertEqual(path.read_bytes(),actual)
        self.assertEqual(rows[0]['references'][0]['glosses'],['登记修订'])


if __name__=='__main__':unittest.main()
