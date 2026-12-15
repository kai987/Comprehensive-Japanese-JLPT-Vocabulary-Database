"""Recover reviewed bytes before opening any synthesis session."""
from array import array
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import hashlib
import json
import subprocess
import tempfile

from publish import HOST, download

ROOT = Path(__file__).resolve().parents[2]
SEALED = '23ac1547a00ff293df719c32f56947ea118a3d0729c5d7afe0ef1596e15fe4cb'


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def frames(raw):
    offset = count = 0
    while offset < len(raw):
        frame = raw[offset:offset+4]
        if len(frame) < 4 or frame[:2] != b'\xff\xfb' or frame[2] & 0xfd != 0x70 or frame[3] & 192 != 192:
            raise ValueError('Unexpected shared audio format')
        offset += 144 * 96000 // 44100 + (frame[2] >> 1 & 1)
        count += 1
    if offset != len(raw) or not 0 < offset <= 262144:
        raise ValueError('Incomplete shared audio')
    return count * 1152


def decode(raw):
    pcm = subprocess.run(['ffmpeg', '-v', 'error', '-nostdin', '-xerror', '-f', 'mp3', '-i', 'pipe:0',
                          '-f', 's16le', '-'], input=raw, capture_output=True, timeout=90, check=True).stdout
    return array('h', pcm)


def store(save, path, raw, samples, origin, source_hash):
    ms = len(samples) * 1000 / 44100
    peak = max(abs(min(samples)), abs(max(samples)))
    if not 180 <= ms <= 30000 or peak < 500 or len(samples) != frames(raw):
        raise ValueError('Incomplete or silent shared clip')
    receipt = dict(ms=ms, peak=peak, bytes=len(raw), sha256=sha(raw), source=origin, sourceSHA256=source_hash)
    save(path, raw)
    save(path.with_suffix('.json'), json.dumps(receipt, sort_keys=True).encode())


def restore(queue, save, work, workers, get=download):
    raw = Path(__file__).with_name('jlpt-root.json').read_bytes()
    if sha(raw) != SEALED:
        raise ValueError('Unrecognized JLPT release')
    previous = json.loads(raw)
    pending = {code: (text, code, path) for text, code, path in queue}
    groups = []
    for hashes in previous.values():
        for name in hashes:
            if not pending:
                break
            raw = (ROOT/'web/public/morioki/v1'/(name+'.json')).read_bytes()
            if sha(raw) != name:
                raise ValueError('Corrupt JLPT index')
            index = json.loads(raw)
            wanted = {k:pending.pop(k)[2] for k in index['clips'] if k in pending}
            if wanted:
                groups.append((index, wanted))

    def recover(group):
        if (work/'pause').exists():
            raise SystemExit('Paused before audio recovery')
        index, wanted = group
        status, data = get(HOST+index['pack']+'.bin')
        if status != 200 or sha(data) != index['pack'] or len(data) != index['size']:
            raise ValueError('Unable to verify the published JLPT pack')
        # Decode each needed pack only once, then check every clip boundary.
        pcm = decode(data)
        pos = sample = 0
        for code,(start,size,h) in sorted(index['clips'].items(), key=lambda pair:pair[1][0]):
            raw = data[start:start+size]
            if start != pos or len(raw) != size or sha(raw) != h:
                raise ValueError('Inconsistent JLPT pack offset or digest')
            count = frames(raw)
            if code in wanted:
                store(save,wanted[code],raw,pcm[sample:sample+count],'jlpt',h)
            pos += size
            sample += count
        if sample != len(pcm) or pos != len(data):
            raise ValueError('Incomplete audio pack')

    with ThreadPoolExecutor(max_workers=workers) as pool:
        for _ in pool.map(recover,groups):
            pass
    if pending:
        with tempfile.TemporaryDirectory() as tmp:
            entries = [(code,text) for text,code,path in pending.values()]
            output = subprocess.run(['node',str(Path(__file__).with_name('secondary.mjs')),tmp],
                                    input=json.dumps(entries).encode(), stdout=subprocess.PIPE, check=True)
            for code, receipt in json.loads(output.stdout).items():
                text, _, path = pending.pop(code)
                raw = (Path(tmp)/(code+'.mp3')).read_bytes()
                if sha(raw) != receipt['sha256'] or text != receipt['text']:
                    raise ValueError('Historical source mismatch')
                # Pack format contains audio frames only. Retain the source
                # digest and remove legacy file-level metadata without encoding.
                if raw.startswith(b'ID3'):
                    raw = raw[10+sum(n << (7*(3-i)) for i,n in enumerate(raw[6:10])):]
                if raw[21:25] in (b'Info',b'Xing'):
                    raw = raw[144*96000//44100+(raw[2] >> 1 & 1):]
                store(save,path,raw,decode(raw),receipt['provider'],receipt['sha256'])
    return list(pending.values())
