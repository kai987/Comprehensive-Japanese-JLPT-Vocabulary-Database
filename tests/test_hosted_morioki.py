"""Offline release checks for every indexed vocabulary, prompt and example binding."""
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
        self.assertEqual(release['counts'], {'sentence': 12019, 'reading': 237272, 'dictation': 25})
        self.assertEqual(release['source']['kbps'], 96)
        self.assertEqual(release['source']['hz'], 44100)
        buckets = {'sentence': 256, 'reading': 2048, 'dictation': 1}
        keys = {kind: set() for kind in buckets}
        packs = set()
        self.assertEqual(set(json.loads(raw)), set(buckets))
        self.assertEqual(digest(json.dumps(json.loads(raw)['reading'], separators=(',', ':')).encode()),
                         'bdd209ad6b0eee1539bdd746e3e60c975aea48624a72bbabb14ec74813f1b84d')
        local_files = set()
        for kind, ids in json.loads(raw).items():
            self.assertEqual(len(ids), buckets[kind])
            total = 0
            for position, name in enumerate(ids):
                index_path = ASSETS / (name+'.json')
                local_files.add(index_path)
                data = index_path.read_bytes()
                self.assertEqual(digest(data), name)
                index = json.loads(data)
                self.assertLessEqual(len(data), 65536)
                self.assertTrue(0 < index['size'] <= 4 * 1024 * 1024)
                self.assertRegex(index['pack'], '^[a-f0-9]{64}$')
                self.assertNotIn(index['pack'], packs)
                packs.add(index['pack'])
                offset = 0
                for code, (start, size, checksum) in index['clips'].items():
                    self.assertRegex(code, '^[a-f0-9]{64}$')
                    self.assertEqual(int(code[:3], 16) * len(ids) // 4096, position)
                    self.assertEqual(start, offset)
                    self.assertTrue(0 < size <= 262144)
                    self.assertRegex(checksum, '^[a-f0-9]{64}$')
                    offset += size
                    keys[kind].add(code)
                self.assertEqual(offset, index['size'])
                total += offset
            self.assertEqual(total, release[kind+'Bytes'])
            self.assertEqual(len(keys[kind]), release['counts'][kind])
        # Pin the complete original key sets independent of MP3 encoding.
        self.assertEqual(digest(''.join(sorted(keys['reading'])).encode()),
                         '523cfc5129e8b6b10365876f71565974f36db59d6a14937f342eb54de0527e83')
        self.assertEqual(digest(''.join(sorted(keys['dictation'])).encode()),
                         '733704745200fd39b37453f247a872ad7de6f4dcd8460e3e79b99f1699a72ed9')
        self.assertEqual(digest(''.join(sorted(keys['sentence'])).encode()),
                         'f02ef0331f9d03e8ba48dc518044419dcf43a13bb48a00755eb54907e251d684')
        self.assertEqual(local_files, set(ASSETS.iterdir()))
        self.assertEqual(sum(f.stat().st_size for f in local_files), release['pagesBytes'])

        course = [r for c in load('web/src/progress-courses.json') for r in c['rows']]
        prompts = load('web/src/dictation.json')
        self.assertEqual((len(course), len(prompts)), (7777, 25))
        self.assertEqual({digest(('reading\n'+p['kana']).encode()) for p in prompts}, keys['dictation'])
        self.assertFalse(keys['dictation'] & keys['reading'])
        for text in [row[2] for row in course]:
            self.assertIn(digest(('reading\n'+text).encode()), keys['reading'])
        source = ROOT / 'scripts/expression-examples/drafts.jsonl'
        examples = [json.loads(line) for line in source.read_bytes().splitlines()]
        self.assertEqual(len(examples), 12019)
        for example in examples:
            self.assertIn(digest(('reading\n'+example['pair']['reading']).encode()), keys['reading'])
        self.assertEqual({digest(('sentence\n'+row['ja']).encode()) for row in examples}, keys['sentence'])
