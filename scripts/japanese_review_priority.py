"""Bounded, deterministic review ordering; priority never supplies sense evidence."""
from __future__ import annotations

import hashlib
import heapq
import json
from pathlib import Path
from urllib.parse import urlsplit

try:
    from . import japanese_layer as layer
except ImportError:
    import japanese_layer as layer

LEVELS = ('N1', 'N2', 'N3', 'N4', 'N5')
CATEGORIES = {'candidates': 0, 'unreviewed': 1, 'missing': 2}


def load_priority(value):
    if isinstance(value, (str, Path)):
        raw = Path(value).read_bytes()
        report = json.loads(raw)
    else:
        report = value
        raw = layer.canonical(value)
    layer.require(isinstance(report, dict) and set(report) == {'schema', 'title', 'words'}
                  and type(report['schema']) is int and report['schema'] == 1
                  and layer.nonempty(report['title']), 'invalid Japanese priority document')
    words = report['words']
    layer.require(isinstance(words, list) and 1 <= len(words) <= 5000,
                  'Japanese priority document must contain 1..5000 words')
    identities = set()
    fields = {'id', 'form', 'reading', 'tier', 'reason', 'sourceUrl'}
    for word in words:
        layer.require(isinstance(word, dict) and set(word) == fields
                      and layer.positive(word['id']) and type(word['tier']) is int
                      and word['tier'] in (0, 1)
                      and all(layer.nonempty(word[key]) for key in ('form', 'reading', 'reason', 'sourceUrl')),
                      'invalid Japanese priority word')
        url = urlsplit(word['sourceUrl'])
        layer.require(url.scheme == 'https' and bool(url.hostname) and not url.username
                      and not url.password and not any(char.isspace() for char in word['sourceUrl']),
                      'Japanese priority source URL must be public HTTPS')
        identity = (word['id'], word['form'], word['reading'])
        layer.require(identity not in identities, 'duplicate Japanese priority word')
        identities.add(identity)
    return report, hashlib.sha256(raw).hexdigest()


class _Choice:
    __slots__ = ('key', 'item')

    def __init__(self, key, item):
        self.key, self.item = key, item

    def __lt__(self, other):
        # heapq's minimum is the worst retained result, ready for replacement.
        return self.key > other.key


class PrioritySelection:
    def __init__(self, priority=None, prefer_level=None, only_priority=False):
        layer.require(prefer_level in (None, *LEVELS), 'invalid Japanese preferred level')
        layer.require(type(only_priority) is bool and (not only_priority or priority is not None),
                      'only-priority requires an explicit priority document')
        self.report, self.fingerprint = load_priority(priority) if priority is not None else (None, None)
        self.prefer_level, self.only_priority = prefer_level, only_priority
        self.words = self.report['words'] if self.report else []
        self.by_entry = {}
        for index, word in enumerate(self.words):
            self.by_entry.setdefault(word['id'], []).append((index, word))
        self.seen, self.matches = set(), {}
        self.heap = []

    def observe(self, entry):
        selected = self.by_entry.get(entry['id'], [])
        if not selected:
            return
        actual = {(pair['form'], pair['reading']) for pair in entry['pairs']}
        matched = [(index, word) for index, word in selected if (word['form'], word['reading']) in actual]
        self.seen.update(index for index, _ in matched)
        self.matches[entry['id']] = matched

    def rank(self, entry, item):
        selected = self.matches.get(entry['id'], [])
        if selected:
            if 'source' in item:
                allowed = {(pair['form'], pair['reading']) for pair in item['source']['pairs']}
            else:
                sense = next(sense for sense in entry['senses'] if sense['id'] == item['sense'])
                allowed = layer.sense_pairs(entry, sense)
            selected = [(index, word) for index, word in selected if (word['form'], word['reading']) in allowed]
        if selected:
            tier = min(word['tier'] for _, word in selected)
            chosen = [(index, word) for index, word in selected if word['tier'] == tier]
            return {'tier': tier, 'order': min(index for index, _ in chosen),
                    'reasons': list(dict.fromkeys(word['reason'] for _, word in chosen)),
                    'words': [{key: value for key, value in word.items() if key != 'tier'} for _, word in chosen]}
        preferred = self.prefer_level and any(row.get('level') == self.prefer_level for row in entry.get('levels', []))
        return {'tier': 2 if preferred else 3, 'order': len(self.words),
                'reasons': ['Community level preference: ' + self.prefer_level] if preferred else [], 'words': []}

    def offer(self, entry, item, limit):
        priority = self.rank(entry, item)
        if self.only_priority and priority['tier'] > 1:
            return
        row = {**item, 'priority': priority}
        key = (priority['tier'], priority['order'], CATEGORIES[item['kind']], item['id'],
               item.get('sense', 0), item.get('source', {}).get('key', ''))
        choice = _Choice(key, row)
        if len(self.heap) < limit:
            heapq.heappush(self.heap, choice)
        elif key < self.heap[0].key:
            heapq.heapreplace(self.heap, choice)

    def items(self):
        return [choice.item for choice in sorted(self.heap, key=lambda choice: choice.key)]

    def metadata(self):
        return {'schema': 1, 'title': self.report['title'] if self.report else None,
                'priorityFileSha256': self.fingerprint, 'preferLevel': self.prefer_level,
                'onlyPriority': self.only_priority, 'priorityWordCount': len(self.words),
                'matchedPriorityWords': len(self.seen),
                'unmatchedPriorityWords': [word for index, word in enumerate(self.words) if index not in self.seen],
                'ordering': 'explicit/project tier, public lesson tier, preferred community level, other; document order then candidate/unreviewed/missing and stable identity',
                'note': 'Selection priority is not semantic evidence or human approval. Exact stored spelling/reading pairs and each item scope remain required.'}
