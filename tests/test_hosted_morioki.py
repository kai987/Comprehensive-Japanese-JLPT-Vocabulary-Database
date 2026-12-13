"""Offline release checks for every known course, prompt and example binding."""
import hashlib
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / 'web/public/morioki/v1'


def digest(data):
    return hashlib.sha256(data).hexdigest()


def load(path):
    return json.loads((ROOT / path).read_bytes())


class PublishedAudioTests(unittest.TestCase):
    def test_audio_release_matches_sources_and_packs(self):
        release = load('tools/morioki/audio-release.json')
        raw = (ROOT / 'web/src/morioki-packs.json').read_bytes()
        self.assertEqual(digest(raw), release['rootSHA256'])
        keys = {'sentence': set(), 'reading': set()}
        local_files = set()
        for kind, ids in json.loads(raw).items():
            self.assertEqual(len(ids), 256)
            total = 0
            for position, name in enumerate(ids):
                index_path = ASSETS / (name+'.json')
                local_files.add(index_path)
                data = index_path.read_bytes()
                self.assertEqual(digest(data), name)
                index = json.loads(data)
                if kind == 'reading':
                    pack = ASSETS / (index['pack']+'.bin')
                    local_files.add(pack)
                    self.assertEqual(digest(pack.read_bytes()), index['pack'])
                    self.assertEqual(pack.stat().st_size, index['size'])
                offset = 0
                for code, (start, size, checksum) in index['clips'].items():
                    self.assertEqual(int(code[:2], 16), position)
                    self.assertEqual(start, offset)
                    self.assertTrue(0 < size <= 262144)
                    self.assertRegex(checksum, '^[a-f0-9]{64}$')
                    offset += size
                    keys[kind].add(code)
                self.assertEqual(offset, index['size'])
                total += offset
            self.assertEqual(total, release[kind+'Bytes'])
        self.assertEqual(local_files, set(ASSETS.iterdir()))
        self.assertEqual(sum(f.stat().st_size for f in local_files), release['pagesBytes'])

        course = [r for c in load('web/src/progress-courses.json') for r in c['rows']]
        prompts = load('web/src/dictation.json')
        self.assertEqual((len(course), len(prompts)), (7777, 25))
        for text in [row[2] for row in course] + [p['kana'] for p in prompts]:
            self.assertIn(digest(('reading\n'+text).encode()), keys['reading'])
        source = ROOT / 'scripts/expression-examples/drafts.jsonl'
        examples = [json.loads(line) for line in source.read_bytes().splitlines()]
        self.assertEqual(len(examples), 12019)
        for example in examples:
            self.assertIn(digest(('reading\n'+example['pair']['reading']).encode()), keys['reading'])
        self.assertEqual({digest(('sentence\n'+row['ja']).encode()) for row in examples}, keys['sentence'])
