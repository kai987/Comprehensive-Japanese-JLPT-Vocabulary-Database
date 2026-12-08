import copy
import unittest

from scripts.chinese_gloss_variants import gloss_pairs, valid_gloss_pairs, variant_text


class GlossVariantTests(unittest.TestCase):
    def assert_pair(self, source, target, rule, kind=''):
        rows = gloss_pairs([(kind, source)], [(kind, target)])
        self.assertEqual(rows, [{'kind': kind, 'source': source, 'target': target, 'rule': rule}])
        self.assertTrue(valid_gloss_pairs(rows))
        reverse = gloss_pairs([(kind, target)], [(kind, source)])
        self.assertEqual(reverse, [{'kind': kind, 'source': target, 'target': source, 'rule': rule}])
        return rows

    def test_hyphen_allowlist_is_complete_phrase_only(self):
        self.assert_pair('computer human interface', 'computer-human interface', 'hyphen_phrase')
        self.assert_pair('room-service', 'room service', 'hyphen_phrase')
        for source, target in [
            ('re-creation', 'recreation'),
            ('re-sign', 'resign'),
            ('pitch black', 'pitch-black'),
            ('noncommissioned officer', 'non-commissioned officer'),
            ('a computer human interface', 'a computer-human interface'),
            ('room-service (hotel)', 'room service (hotel)'),
        ]:
            with self.subTest(source=source):
                self.assertIsNone(gloss_pairs([('', source)], [('', target)]))

    def test_icecream_keeps_qualifiers_and_case(self):
        self.assert_pair('icecream cone popular in Akita Prefecture',
                         'ice cream cone popular in Akita Prefecture', 'ice_cream')
        self.assert_pair('thick toast with honey (and often with fruit, icecream, etc.)',
                         'thick toast with honey (and often with fruit, ice cream, etc.)', 'ice_cream')
        self.assert_pair('icecream and icecream', 'ice cream and ice cream', 'ice_cream')
        for text in ['Icecream', 'ICECREAM', 'nicecream', 'icecreams', 'icecream2',
                     'icecream_shop', 'an-icecream', "icecream's", 'icecream’s',
                     'éicecream', 'icecream味', 'icecream\u0301', 'icecream‐like']:
            with self.subTest(text=text):
                self.assertEqual(variant_text(text), text)
        self.assertIsNone(gloss_pairs([('', 'icecream (dessert)')],
                                     [('', 'ice cream (brand)')]))

    def test_dates_keep_year_era_and_every_qualifier(self):
        examples = [
            ('Hitachi Fudoki (description of the culture, climate, etc. of Hitachi province; approx. 720 CE)',
             'Hitachi Fudoki (description of the culture, climate, etc. of Hitachi province; ca. 720 CE)'),
            ('Mahabharata (Sanskrit Hindu epic, circa 400 CE)',
             'Mahabharata (Sanskrit Hindu epic, ca. 400 CE)'),
            ('The Art of War (military text by Sun Tzu; c. 5th century BCE)',
             'The Art of War (military text by Sun Tzu; ca. 5th century BCE)'),
            ('Omoro Sōshi (compilation of ancient songs and poems from Okinawa from c. 12th century)',
             'Omoro Sōshi (compilation of ancient songs and poems from Okinawa from ca. 12th century)'),
            ('book (copy (circa 100 BCE), manuscript)',
             'book (copy (ca. 100 BCE), manuscript)'),
        ]
        for source, target in examples:
            with self.subTest(source=source):
                self.assert_pair(source, target, 'approximate_date')
                self.assertEqual(variant_text(target), target)
        for target in ['book (ca. 720 BCE)', 'book (ca. 721 CE)', 'book (ca. 720 CE; later copy)']:
            self.assertIsNone(gloss_pairs([('', 'book (approx. 720 CE)')], [('', target)]))

    def test_dates_require_balanced_parentheses_and_explicit_date_shape(self):
        unchanged = [
            'circa 720 CE', 'book circa 720 CE', 'book (circa 720 CE',
            'book ) (circa 720 CE)', 'book ((circa 720 CE)',
            'book (Circa 720 CE)', 'book (circa ７２０ CE)', 'book (circa 720 ce)',
            'book (circa 720 AD)', 'book (circa 720)', 'book (circa 720CE)',
            'book (c 720 CE)', 'book (ca 720 CE)', 'book (circa. 720 CE)',
            'book (approx 720 CE)', 'book (circa 12 Century)',
            'book (circa 12th Century)', 'book (circa 12thcentury)',
            'book (approx. 720 CEfoo)', 'book (approx. 720 CE語)',
            'book (approx. 720 CE-730 CE)', 'book (mid-c. 5th century)',
            'book (c.  720 CE)', 'book (c.\t720 CE)',
        ]
        for text in unchanged:
            with self.subTest(text=text):
                self.assertEqual(variant_text(text), text)

    def test_all_original_glosses_and_kind_are_required(self):
        source = [('', 'computer human interface'), ('', 'CHI')]
        target = [('', 'CHI'), ('', 'computer-human interface')]
        rows = gloss_pairs(source, target)
        self.assertEqual(rows, [
            {'kind': '', 'source': 'CHI', 'target': 'CHI', 'rule': 'exact'},
            {'kind': '', 'source': 'computer human interface', 'target': 'computer-human interface', 'rule': 'hyphen_phrase'},
        ])
        self.assertTrue(valid_gloss_pairs(rows))
        self.assertIsNone(gloss_pairs(source, target[1:]))
        self.assertIsNone(gloss_pairs(source, target + [('', 'interface')]))
        self.assertIsNone(gloss_pairs([('lit', 'room-service')], [('', 'room service')]))
        self.assert_pair('room-service', 'room service', 'hyphen_phrase', 'lit')

    def test_alias_collisions_are_rejected_in_both_directions(self):
        # Real 1044510 / 1958530 / 2085210: source has both spellings,
        # target has one. Deduplication must not manufacture a bijection.
        for suffix in [' soda', ' cup']:
            aliases = [('', 'ice cream' + suffix), ('', 'icecream' + suffix)]
            single = [('', 'ice cream' + suffix)]
            self.assertIsNone(gloss_pairs(aliases, single))
            self.assertIsNone(gloss_pairs(single, aliases))
            self.assertIsNone(gloss_pairs(aliases, aliases))
        self.assertIsNone(gloss_pairs([('', 'room-service'), ('', 'room-service')],
                                     [('', 'room service'), ('', 'room service')]))

    def test_composed_rules_only_block_competitors_not_create_positive_evidence(self):
        source = 'icecream (circa 400 CE)'
        target = 'ice cream (ca. 400 CE)'
        self.assertEqual(variant_text(source), target)
        self.assertIsNone(gloss_pairs([('', source)], [('', target)]))
        # Different glosses may each have one independently verifiable rule.
        rows = gloss_pairs([('', 'room-service'), ('', 'book (circa 400 CE)')],
                           [('', 'room service'), ('', 'book (ca. 400 CE)')])
        self.assertTrue(valid_gloss_pairs(rows))

    def test_no_casefold_unicode_normalization_or_parenthetical_erasure(self):
        for source, target in [('US', 'us'), ('Black Scraper (fish)', 'black scraper (fish)'),
                               ('eastern old Japanese', 'Eastern Old Japanese'),
                               ('cafe\u0301', 'café'), ('word (figurative)', 'word'),
                               ('brains', 'brain'), ('to go too far', 'to go to extremes')]:
            self.assertEqual(variant_text(source), source)
            self.assertIsNone(gloss_pairs([('', source)], [('', target)]))

    def test_evidence_schema_order_uniqueness_and_rule_are_not_trusted(self):
        good = gloss_pairs([('', 'computer human interface'), ('', 'CHI')],
                           [('', 'computer-human interface'), ('', 'CHI')])
        bad_cases = [None, {}, [], tuple(good), good[::-1], good + [good[-1]]]
        for field, value in [('extra', 'x'), ('rule', 'exact'), ('kind', 1),
                             ('source', ''), ('target', 'different meaning')]:
            rows = copy.deepcopy(good)
            rows[-1][field] = value
            bad_cases.append(rows)
        missing = copy.deepcopy(good)
        del missing[-1]['kind']
        bad_cases.append(missing)
        bad_cases.append([{'kind': '', 'source': 'same', 'target': 'same', 'rule': 'exact'}])
        for rows in bad_cases:
            with self.subTest(rows=rows):
                self.assertFalse(valid_gloss_pairs(rows))

    def test_nonempty_collections_and_valid_pair_shapes(self):
        good = [('', 'room service')]
        for bad in [None, [], {}, 'room-service', [('room-service',)],
                    [('', None)], [('', '')], [('', '   ')], [(None, 'room-service')]]:
            with self.subTest(bad=bad):
                self.assertIsNone(gloss_pairs(bad, good))
                self.assertIsNone(gloss_pairs(good, bad))
        self.assertIsNone(gloss_pairs([('', 'same')], [('', 'same')]))

    def test_evidence_requires_already_normalized_nonempty_text(self):
        for source, target in [(' icecream', ' ice cream'),
                               ('icecream ', 'ice cream '),
                               ('icecream  cup', 'ice cream  cup'),
                               ('icecream\tcup', 'ice cream\tcup'),
                               ('icecream (cafe\u0301)', 'ice cream (cafe\u0301)')]:
            with self.subTest(source=source):
                self.assertIsNone(gloss_pairs([('', source)], [('', target)]))
                self.assertFalse(valid_gloss_pairs([
                    {'kind': '', 'source': source, 'target': target, 'rule': 'ice_cream'}
                ]))
        self.assert_pair('icecream (café)', 'ice cream (café)', 'ice_cream')
        for separator in ['\u001c', '\u001d', '\u001e', '\u001f', '\u0085', '\ufeff']:
            source = 'icecream' + separator + 'cup'
            target = 'ice cream' + separator + 'cup'
            with self.subTest(separator=repr(separator)):
                self.assertIsNone(gloss_pairs([('', source)], [('', target)]))
                self.assertFalse(valid_gloss_pairs([
                    {'kind': '', 'source': source, 'target': target, 'rule': 'ice_cream'}
                ]))

    def test_unicode_codepoint_sorting_does_not_use_utf16_or_locale_order(self):
        rows = gloss_pairs([('𠀀', 'room-service'), ('\ue000', 'icecream')],
                           [('𠀀', 'room service'), ('\ue000', 'ice cream')])
        self.assertEqual([row['kind'] for row in rows], ['\ue000', '𠀀'])
        self.assertTrue(valid_gloss_pairs(rows))


if __name__ == '__main__':
    unittest.main()
