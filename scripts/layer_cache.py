"""Content-addressed, verified intermediate public dictionary databases.

Only the three public-source build stages are cached. Private exam/frequency
databases are never accepted. Restore uses exact identities (no prefix fallback).
"""
import argparse, hashlib, json, shutil, sqlite3, sys, tempfile, unicodedata
from contextlib import closing
from pathlib import Path
from lxml import etree as ET
from . import vocab

ROOT=Path(__file__).resolve().parents[1]
LAYERS=('master','examples','chinese')
DB='database.sqlite'
MANIFEST='layer.json'
MAX_DB_BYTES=1536*1024*1024

def encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode('utf-8')

def fingerprint(value):
    return hashlib.sha256(encode(value)).hexdigest()

def file_info(path):
    return {'sha256':vocab.digest(path),'bytes':path.stat().st_size}

def identities(source,tomoshi):
    source,tomoshi=Path(source),Path(tomoshi)
    with closing(sqlite3.connect(':memory:')) as db:
        engine=db.execute('SELECT sqlite_source_id()').fetchone()[0]
    common={'schema':1,'python':sys.version,'unicode':unicodedata.unidata_version,
            'sqlite':engine,'lxml':list(ET.LXML_VERSION),'libxml':list(ET.LIBXML_VERSION),
            'requirements':vocab.digest(ROOT/'requirements.txt'),
            'cache_protocol':vocab.digest(Path(__file__))}
    def code(*names):return {n:vocab.digest(ROOT/'scripts'/n) for n in names}
    master={**common,'layer':'master','source':vocab.digest(source/'JMdict_NG.gz'),'code':code('vocab.py')}
    parent=fingerprint(master)
    example={**common,'layer':'examples','master':parent,'master_source':master['source'],
             'source':vocab.digest(source/'JMdict_e_NG_examp.gz'),'code':code('examples.py')}
    chinese={**common,'layer':'chinese','master':parent,'master_source':master['source'],
             'source':vocab.digest(tomoshi),'corrections':vocab.digest(ROOT/'scripts'/'chinese-corrections.json'),
             'code':code('chinese.py','chinese_corrections.py','frequencies.py','priority.py','public_tomoshi.py','production_build.py')}
    return dict(zip(LAYERS,(master,example,chinese)))

def require(condition,message):
    if not condition:raise ValueError(message)

def verify_database(path,identity,report,expected_entries=None,*,integrity=True):
    with closing(vocab.connect(path)) as db:
        if integrity:
            require(not db.execute('PRAGMA foreign_key_check').fetchone() and db.execute('PRAGMA integrity_check').fetchone()[0]=='ok','layer SQLite integrity failed')
        kind=identity['layer']
        if kind=='master':
            meta=dict(db.execute('SELECT key,value FROM metadata'))
            require(meta.get('sha256')==identity['source'] and meta.get('schema_version')=='1','master source mismatch')
            require(vocab.stats(db)==report and report['entries']>0,'master report mismatch')
            if expected_entries is not None:require(report['entries']==expected_entries,'entry count mismatch')
        elif kind=='examples':
            meta=dict(db.execute('SELECT key,value FROM metadata'))
            require(meta.get('source_sha256')==identity['source'] and meta.get('master_source_sha256')==identity['master_source'] and meta.get('schema_version')=='1.1','example source mismatch')
            actual={'example_records':db.execute('SELECT count(*) FROM sense_examples').fetchone()[0],
                    'unique_examples':db.execute('SELECT count(*) FROM examples').fetchone()[0],
                    'source_ids':db.execute("SELECT count(DISTINCT source_type||':'||source_id) FROM examples WHERE source_id<>''").fetchone()[0],
                    'bilingual_records':db.execute("SELECT count(*) FROM sense_examples s JOIN examples e ON s.example_id=e.id WHERE e.japanese<>'' AND e.english<>''").fetchone()[0],
                    'alignment':dict(db.execute('SELECT alignment,count(*) FROM sense_examples GROUP BY alignment')),
                    'entries_with_examples':db.execute('SELECT count(DISTINCT ent_seq) FROM sense_examples').fetchone()[0]}
            require(actual=={k:report[k] for k in actual} and report['example_records']>0,'example report mismatch')
            if expected_entries is not None:require(report['entries_checked']==expected_entries,'example coverage mismatch')
        elif kind=='chinese':
            from .chinese import NOTE_TABLES
            licenses=dict(db.execute('SELECT name,license FROM source_tables'))
            require(licenses=={n:'CC-BY-SA-4.0' for n in ('entries','zh_defs','vocab_jlpt',*NOTE_TABLES)},'Chinese layer license mismatch')
            links=dict(db.execute('SELECT method,count(*) FROM entry_links GROUP BY method'))
            statuses=dict(db.execute('SELECT status,count(*) FROM translations GROUP BY status'))
            notes=dict(db.execute('SELECT source_table,count(*) FROM notes GROUP BY source_table'))
            linked=dict(db.execute("SELECT n.source_table,count(*) FROM note_links l JOIN notes n ON n.id=l.note_id WHERE l.method='id_and_form' GROUP BY n.source_table"))
            for n in notes:
                if n!='cn_contrast':linked.setdefault(n,0)
            require(report=={'translation_statuses':{'entry_links':links,'sense_statuses':statuses},
                             'note_statuses':{'counts':notes,'links':linked}},'Chinese report mismatch')
        else:raise ValueError('unknown layer')

class LayerCache:
    def __init__(self,root,source,tomoshi):
        self.root=Path(root);self.identities=identities(source,tomoshi)
    def key(self,kind):return fingerprint(self.identities[kind])
    def path(self,kind):return self.root/kind/self.key(kind)
    def load(self,kind,expected_entries=None):
        folder=self.path(kind);identity=self.identities[kind]
        if not folder.exists() and not folder.is_symlink():return None
        try:
            require(folder.is_dir() and not folder.is_symlink(),'invalid layer directory')
            require({p.name for p in folder.iterdir()}=={DB,MANIFEST},'unexpected layer files')
            db,manifest=folder/DB,folder/MANIFEST
            require(all(p.is_file() and not p.is_symlink() for p in (db,manifest)),'invalid layer file')
            require(db.stat().st_size<=MAX_DB_BYTES and manifest.stat().st_size<=1024*1024,'layer size limit')
            info=json.loads(manifest.read_text(encoding='utf-8'))
            require(info['key']==self.key(kind) and info['identity']==identity,'layer identity mismatch')
            require(info['database']==file_info(db) and info['report_sha256']==fingerprint(info['report']),'layer checksum mismatch')
            verify_database(db,identity,info['report'],expected_entries)
            return db,info['report']
        except (OSError,ValueError,KeyError,TypeError,sqlite3.Error) as exc:
            print(f'Layer cache rejected: {kind}: {exc}',file=sys.stderr,flush=True)
            return None
    def use(self,kind,build,expected_entries=None):
        found=self.load(kind,expected_entries)
        if found is not None:return (*found,True)
        folder=self.path(kind);folder.parent.mkdir(parents=True,exist_ok=True)
        if folder.is_symlink():folder.unlink()
        elif folder.exists():
            if folder.is_dir():shutil.rmtree(folder)
            else:folder.unlink()
        with tempfile.TemporaryDirectory(prefix='layer-build-',dir=folder.parent) as tmp:
            stage=Path(tmp)/'sealed';stage.mkdir()
            db=stage/DB;report=build(db)
            # Master/examples builders already ran full FK/integrity checks.
            # The Chinese public builder did not, so enforce them at seal.
            verify_database(db,self.identities[kind],report,expected_entries,integrity=kind=='chinese')
            require(db.stat().st_size<=MAX_DB_BYTES,'layer size limit')
            info={'key':self.key(kind),'identity':self.identities[kind],'database':file_info(db),
                  'report':report,'report_sha256':fingerprint(report)}
            (stage/MANIFEST).write_bytes(encode(info)+b'\n')
            stage.rename(folder)
        return folder/DB,report,False

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('source');p.add_argument('tomoshi');p.add_argument('--github-output',type=Path)
    a=p.parse_args();keys={k:fingerprint(v) for k,v in identities(a.source,a.tomoshi).items()}
    if a.github_output:
        with a.github_output.open('a',encoding='utf-8') as out:
            for kind,key in keys.items():out.write(f'{kind}={key}\n')
    print(json.dumps(keys))
if __name__=='__main__':main()
