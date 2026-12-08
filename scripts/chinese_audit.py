"""Reproducible screening of every original Chinese gloss and registered revision.

Flags are review candidates, not linguistic judgments. Product names, numbers
and the word 'untranslated' can legitimately trigger some of these rules.
Detailed source extracts are optional local outputs, never publication inputs.
"""
import argparse
import json
import re
from collections import Counter
from pathlib import Path
from .chinese_corrections import load, source_hash
from .frequencies import digest, ro

CHECKS=('empty','replacement_character','entity_residue','control_character',
        'html_markup','repeated_segment','unbalanced_punctuation','ascii_only','placeholder')
ENTITY=re.compile(r'&(?:[a-zA-Z][a-zA-Z0-9_-]*|#\d+|#x[0-9a-fA-F]+);')
PLACEHOLDER=re.compile(r'待翻译|暂无翻译|无法翻译|未翻译|翻译失败|作为.{0,5}语言模型|抱歉.{0,5}无法|\bTODO\b|\bundefined\b|\bnull\b',re.I)


def flags(text):
    parts=[p.strip() for p in re.split('[；;]',text) if p.strip()]
    values=(not text.strip(),'\ufffd' in text,bool(ENTITY.search(text)),
            any(ord(c)<32 and c not in '\n\r\t' for c in text),
            bool(re.search(r'</?[A-Za-z][^>]*>',text)),len(parts)!=len(set(parts)),
            any(text.count(a)!=text.count(b) for a,b in [('（','）'),('(',')'),('「','」'),('【','】')]),
            bool(text) and all(ord(c)<128 for c in text),bool(PLACEHOLDER.search(text)))
    return [name for name,present in zip(CHECKS,values) if present]


def scan(source,correction_rows=None):
    source=Path(source)
    records=load() if correction_rows is None else correction_rows
    revisions={(r['id'],r['sourceSense']):r for r in records}
    counts=Counter(entries=0,senses=0,invalid_sense_keys=0,invalid_glosses=0)
    levels=Counter();before=Counter(dict.fromkeys(CHECKS,0));after=before.copy()
    revised=Counter(source_matched=0,source_changed=0);seen=set();details=[]
    with ro(source) as db:
        query='''SELECT e.id,e.data,z.data,v.level FROM entries e
                 JOIN zh_defs z ON e.id=z.entry_id AND z.locale='zh-CN'
                 LEFT JOIN vocab_jlpt v ON v.entry_id=e.id ORDER BY CAST(e.id AS INTEGER)'''
        for sid,raw,zraw,level in db.execute(query):
            entry=json.loads(raw);translated=json.loads(zraw)['senses'];counts['entries']+=1
            if set(translated)!={str(i) for i in range(len(entry['senses']))}:
                counts['invalid_sense_keys']+=1
            for i,sense in enumerate(entry['senses']):
                counts['senses']+=1;levels[level or 'unclassified']+=1
                original=translated.get(str(i),{});glosses=original.get('glosses',[])
                if not isinstance(glosses,list) or any(not isinstance(g,dict) or not isinstance(g.get('text'),str) for g in glosses):
                    counts['invalid_glosses']+=1;continue
                old='；'.join(g['text'] for g in glosses);new=old;key=(int(sid),i)
                correction=revisions.get(key)
                if correction:
                    seen.add(key)
                    if source_hash(entry,i,original)==correction['sourceHash']:
                        revised['source_matched']+=1;new='；'.join(correction['glosses'])
                    else:revised['source_changed']+=1
                old_flags,new_flags=flags(old),flags(new);before.update(old_flags);after.update(new_flags)
                if old_flags or new_flags:
                    details.append({'id':int(sid),'sourceSense':i,'level':level,
                        'forms':[f['text'] for f in entry['kanji']],
                        'readings':[r['text'] for r in entry['kana']],
                        'english':[g['text'] for g in sense['glosses'] if g['lang']=='eng'],
                        'before':old,'after':new,'flagsBefore':old_flags,'flagsAfter':new_flags})
    revised['missing_source']=len(revisions.keys()-seen)
    return {'source_sha256':digest(source),'scope':'All zh-CN source senses; correction matching here checks the source only. Production additionally requires verified entry identity.',
            'counts':dict(counts),'senses_by_level':dict(levels),'flags_before':dict(before),'flags_after':dict(after),
            'corrections':dict(revised),'note':'Screening flags require review. Passing these rules does not establish semantic accuracy.'},details


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('source',type=Path);p.add_argument('output',type=Path)
    p.add_argument('--details',type=Path,help='Optional local source extracts for review')
    a=p.parse_args();summary,details=scan(a.source)
    a.output.write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if a.details:a.details.write_text(json.dumps(details,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
