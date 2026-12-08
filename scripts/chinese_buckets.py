"""Bucket copies of public Chinese sidecars; the original SDK files stay intact."""
import json

SCHEMA=1
BUCKET_COUNT=64
INDEX='chinese/index.json'
FILES=frozenset((INDEX,*(f'chinese/{kind}/{i}.json' for kind in ('references','supplements') for i in range(BUCKET_COUNT))))

def encode(value):return json.dumps(value,ensure_ascii=False,separators=(',',':'))
def equal_json(left,right):
    # Python's True == 1 must not allow a copied bucket to change JSON types.
    return json.dumps(left,sort_keys=True,ensure_ascii=False)==json.dumps(right,sort_keys=True,ensure_ascii=False)

def write_chinese_buckets(root,references,supplements):
    dest=root/'chinese';dest.mkdir();(dest/'references').mkdir();(dest/'supplements').mkdir()
    refs=[[] for _ in range(BUCKET_COUNT)];extra=[[] for _ in range(BUCKET_COUNT)]
    for row in references:refs[row['id']%BUCKET_COUNT].append(row)
    for row in supplements:extra[row['id']%BUCKET_COUNT].append(row)
    counts=[]
    for i in range(BUCKET_COUNT):
        (dest/'references'/f'{i}.json').write_text(encode(refs[i]),encoding='utf-8')
        (dest/'supplements'/f'{i}.json').write_text(encode(extra[i]),encoding='utf-8')
        counts.append([i,len(refs[i]),len(extra[i]),len({r['id'] for r in extra[i]})])
    (root/INDEX).write_text(encode(counts),encoding='utf-8')
    return {'files':len(FILES),'reference_entries':sum(r[1] for r in counts),'supplement_rows':sum(r[2] for r in counts)}

def validate_chinese_buckets(root,m,files,references,supplements):
    """Compare every bucket to the independently validated full SDK sidecars."""
    version=m['version'];dest=root/version
    actual_files={name.removeprefix(version+'/') for name in files if name.startswith(version+'/chinese/')}
    if actual_files!=FILES:raise ValueError('missing or unexpected Chinese bucket')
    counts=json.loads((dest/INDEX).read_text(encoding='utf-8'));expected_counts=[]
    for i in range(BUCKET_COUNT):
        ref=[r for r in references if r['id']%BUCKET_COUNT==i]
        extra=[r for r in supplements if r['id']%BUCKET_COUNT==i]
        if not equal_json(json.loads((dest/'chinese/references'/f'{i}.json').read_text(encoding='utf-8')),ref):raise ValueError('Chinese reference bucket differs from full sidecar')
        if not equal_json(json.loads((dest/'chinese/supplements'/f'{i}.json').read_text(encoding='utf-8')),extra):raise ValueError('Chinese supplement bucket differs from full sidecar')
        expected_counts.append([i,len(ref),len(extra),len({r['id'] for r in extra})])
    if not equal_json(counts,expected_counts):raise ValueError('Chinese bucket counts differ from full sidecars')
    return {'files':len(FILES),'buckets':BUCKET_COUNT}
