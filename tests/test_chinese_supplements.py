import json,tempfile,unittest
from pathlib import Path
from scripts import chinese_supplements as cs
from copy import deepcopy

class SupplementTests(unittest.TestCase):
    def setUp(self):
        self.row=deepcopy(cs.load()[(1400800,2)])
        self.entry={'id':1400800,'forms':['相'],'readings':['あい'],'senses':[deepcopy(self.row['source']['sense'])],'translations':[]}
    def build(self,entry):
        s=cs.Supplements({(1400800,2):self.row});s.match(entry);return s.finish()
    def test_exact_source_and_provenance(self):
        rows=self.build(self.entry);self.assertEqual(len(rows),1)
        self.assertEqual(rows[0]['glosses'],['增添庄重、郑重或正式的语气'])
        self.assertEqual(rows[0]['reviewStatus'],'unreviewed')
        cs.validate_entry(self.entry,cs.validate(rows)[1400800])
    def test_stale_and_existing_translation_skip(self):
        for field,value in [('notes',[]),('pos',['n']),('glosses',[{'lang':'eng','text':'changed','kind':None}])]:
            changed=deepcopy(self.entry);changed['senses'][0][field]=value
            self.assertEqual(self.build(changed),[])
        changed=deepcopy(self.entry);changed['translations']=[{'master_sense':2,'glosses':[{'text':'新译文'}]}]
        self.assertEqual(self.build(changed),[])
        rows=self.build(self.entry)
        with self.assertRaisesRegex(ValueError,'supplement target'):cs.validate_entry(changed,cs.validate(rows)[1400800])
    def test_invalid_input(self):
        with tempfile.TemporaryDirectory() as t:
            p=Path(t)/'data.json'
            for data in [[self.row,self.row],[{**self.row,'glosses':[]}],[{**self.row,'method':'fake'}]]:
                p.write_text(json.dumps(data))
                with self.assertRaises(ValueError):cs.load(p)
    def test_tampered_hash(self):
        rows=self.build(self.entry);rows[0]['sourceHash']='0'*64
        with self.assertRaisesRegex(ValueError,'supplement target'):cs.validate_entry(self.entry,cs.validate(rows)[1400800])
