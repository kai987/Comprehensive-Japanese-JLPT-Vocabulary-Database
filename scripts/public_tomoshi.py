"""Public, license-allowlisted Tomoshi sidecar construction."""
from contextlib import closing
try:
    from .frequencies import ro
    from .chinese import import_translations, import_notes, DDL as CHINESE_DDL, NOTE_TABLES
except ImportError:
    from frequencies import ro
    from chinese import import_translations, import_notes, DDL as CHINESE_DDL, NOTE_TABLES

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

