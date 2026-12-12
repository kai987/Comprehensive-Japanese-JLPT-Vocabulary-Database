"""Keep public practice data separate from the historical examination tools."""

from copy import deepcopy
import json
from pathlib import Path
import re
import unittest


def check_public_format(bank):
    """Reject extra fields before a frontend bundle can expose them."""
    def require(condition):
        if not condition:
            raise ValueError('Invalid public reading bank')

    def fingerprint(value):
        return isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)

    require(set(bank) == {'snapshot', 'credit', 'license', 'source', 'sets'})
    require(fingerprint(bank['snapshot']))
    require(bank['source'] == 'https://www.edrdg.org/' and bank['credit'] == 'JMdict © EDRDG')
    require(bank['license'] == 'CC BY-SA 4.0')
    for paper in bank['sets']:
        require(set(paper) == {'id', 'level', 'category', 'review', 'questions', 'digest'})
        require(re.fullmatch(r'N[1-5]-[AB]-v1', paper['id']))
        require(paper['level'] == paper['id'][:2] and fingerprint(paper['digest']))
        require(paper['category'] == 'reading' and paper['review'] == 'catalog-checked')
        require(len(paper['questions']) == 10)
        for n, item in enumerate(paper['questions'], 1):
            require(set(item) == {'id', 'entryId', 'form', 'reading', 'sense', 'choices', 'sourceHash'})
            require(item['id'] == f"{paper['id']}-{n:02}")
            require(fingerprint(item['sourceHash']))
            require(type(item['entryId']) is int and type(item['sense']) is int)
            require(re.fullmatch('[一-龯]{2,3}', item['form']))
            require(item['reading'] in item['choices'] and len(item['choices']) == 4)
            require(all(re.fullmatch('[ぁ-ゖー]{1,16}', value) for value in item['choices']))


class PublicReadingFormatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.bank = json.loads((Path(__file__).resolve().parents[1] / 'web/src/exam-bank.json').read_bytes())

    def test_release_payload_uses_only_permitted_public_fields(self):
        check_public_format(self.bank)

    def test_context_labels_unknown_fields_and_unsupported_credits_rejected(self):
        for depth, change in [(0, {'license': ''}), (0, {'source': 'unknown'}),
                              (1, {'category': 'context', 'review': 'approved'}),
                              (1, {'review': 'human'}), (2, {'reviewNote': 'test'}),
                              (2, {'sourceHash': ''}), (2, {'form': 'This is not a headword'})]:
            bank = deepcopy(self.bank)
            paper = bank['sets'][0]
            [bank, paper, paper['questions'][0]][depth].update(change)
            with self.assertRaises(ValueError):
                check_public_format(bank)
