"""Source boundary tests: identity, language, ILI, quotation and file integrity."""

import copy
import hashlib
import io
import json
import os
import stat
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from scripts import japanese_sources as js


def lmf(body, language='ja', identity='wnja', version='2.1', doctype=''):
    return (f'<?xml version="1.0" encoding="UTF-8"?>{doctype}'
            f'<LexicalResource><Lexicon id="{identity}" language="{language}" '
            f'version="{version}">{body}</Lexicon></LexicalResource>').encode()


JAPANESE_XML = lmf('''
<LexicalEntry id="ja-entry">
 <Lemma writtenForm="開ける" partOfSpeech="v"/>
 <Form writtenForm="アケル" script="kana"/>
 <Form writtenForm="あける" script="hira"/>
 <Sense id="ja-sense" synset="ja-offset-unrelated-to-english"/>
 <Sense id="english-only-sense" synset="english-only"/>
</LexicalEntry>
<LexicalEntry id="unknown-reading">
 <Lemma writtenForm="未知字" partOfSpeech="n"/>
 <Sense id="unknown-reading-sense" synset="ja-offset-unrelated-to-english"/>
</LexicalEntry>
<Synset id="ja-offset-unrelated-to-english" ili="i123" partOfSpeech="v">
 <Definition>閉じたものを開いた状態にする。</Definition>
 <Definition language="en">This must never become Japanese text.</Definition>
 <Example>戸を開ける。</Example>
 <Example xml:lang="en">This must never become a Japanese example.</Example>
</Synset>
<Synset id="english-only" ili="i999" partOfSpeech="v">
 <Definition language="en">English fallback must be excluded.</Definition>
</Synset>''')

ENGLISH_XML = lmf('''
<LexicalEntry id="en-entry">
 <Lemma writtenForm="open" partOfSpeech="v"/>
 <Sense id="en-sense" synset="completely-different-offset"/>
</LexicalEntry>
<LexicalEntry id="en-alternative">
 <Lemma writtenForm="unfasten" partOfSpeech="v"/>
 <Sense id="en-alternative-sense" synset="completely-different-offset"/>
</LexicalEntry>
<Synset id="completely-different-offset" ili="i123" partOfSpeech="v">
 <Definition>cause to become open</Definition>
 <Definition language="ja">これは英語の証拠として使わない。</Definition>
</Synset>''', 'en', 'omw-en', '2.0')

HANDBOOK_XML = '''<headword language="ja">
 <verb>開ける・空ける</verb><verb_kana>あける</verb_kana>
 <definitions>
  <definition no="1">
   <hyoki>空ける</hyoki><gosyaku>中のものを取り除く。</gosyaku>
   <examples>
    <example type="sound">箱を｛空ける｝。</example>
    <example type="anime">席を｛空ける｝。</example>
    <example language="en">Do not import English teaching text.</example>
   </examples>
   <collocation><corpus_examples><entry><example>
    <text>第三者の小説からの引用。</text><source>引用書誌</source>
   </example></entry></corpus_examples></collocation>
   <explanation><example>説明内の文も直接例文ではない。</example></explanation>
  </definition>
  <definition no="2"><hyoki>開ける</hyoki>
   <gosyaku language="en">Exclude an English definition.</gosyaku>
   <examples><example>開ける。</example></examples>
  </definition>
 </definitions>
</headword>'''.encode()


def make_tar(path, members):
    with tarfile.open(path, 'w:xz') as archive:
        for name, content in members.items():
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))


class JapaneseSourceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)

    def wordnet(self, japanese=JAPANESE_XML, english=ENGLISH_XML):
        en_entries, en_synsets, _ = js._read_lmf(
            english, language='en', lexicon_id='omw-en', version='2.0')
        entries, synsets, counts = js._read_lmf(
            japanese, language='ja', lexicon_id='wnja', version='2.1')
        return js._wordnet_records(entries, synsets,
                                   js._english_index(en_entries, en_synsets)), counts

    def handbook(self, xml=HANDBOOK_XML, extra=None):
        path = self.directory / 'handbook.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('xml/akeru.headword.xml', xml)
            for name, data in (extra or {}).items():
                archive.writestr(name, data)
        return js._handbook_records(path)

    def prepare_locked_cache(self):
        lock = copy.deepcopy(js.load_lock())
        for row in lock['files']:
            path = self.directory / row['filename']
            if row['id'] == 'verb_handbook':
                with zipfile.ZipFile(path, 'w') as archive:
                    archive.writestr('xml/akeru.headword.xml', HANDBOOK_XML)
                row['xmlMembers'] = 1
            else:
                xml = JAPANESE_XML if row['id'] == 'wordnet' else ENGLISH_XML
                row['xmlBytes'] = len(xml)
                make_tar(path, {row['xmlMember']: xml,
                                row['licenseMember']: (row['id'] + ' full license\n').encode()})
            row['bytes'] = path.stat().st_size
            row['sha256'] = hashlib.sha256(path.read_bytes()).hexdigest()
        lock_path = self.directory / 'test-source-lock.json'
        lock_path.write_text(json.dumps(lock), encoding='utf-8')
        patcher = patch.object(js, 'LOCK_PATH', lock_path)
        patcher.start()
        self.addCleanup(patcher.stop)
        return lock

    def test_ili_matches_different_identifiers_and_keeps_english_separate(self):
        records, counts = self.wordnet()
        self.assertEqual(len(records), 2)
        row = next(row for row in records if row['sourceEntry'] == 'ja-entry')
        self.assertEqual(row['sourceSense'], 'ja-sense')
        self.assertEqual(row['text'], '閉じたものを開いた状態にする。')
        self.assertEqual(row['examples'], ['戸を開ける。'])
        self.assertEqual(row['englishGlosses'], ['open', 'unfasten'])
        self.assertEqual(row['englishDefinitions'], ['cause to become open'])
        self.assertEqual(counts['definitions:en'], 2)
        self.assertEqual(counts['definitions:ja'], 1)
        self.assertIn({'form': '開ける', 'reading': 'あける'}, row['pairs'])
        self.assertEqual({pair['reading'] for pair in row['pairs']}, {'あける'})
        self.assertNotIn('english-only-sense', [row['sourceSense'] for row in records])

    def test_unknown_reading_is_not_invented(self):
        records, _ = self.wordnet()
        row = next(row for row in records if row['sourceEntry'] == 'unknown-reading')
        self.assertEqual(row['pairs'], [])

    def test_ambiguous_ili_is_not_used_as_evidence(self):
        english = ENGLISH_XML.replace(
            b'</Lexicon>', b'<Synset id="another" ili="i123" partOfSpeech="v">'
            b'<Definition>different meaning</Definition></Synset></Lexicon>')
        rows, _ = self.wordnet(english=english)
        self.assertTrue(all(row['englishGlosses'] == [] for row in rows))
        self.assertTrue(all(row['englishDefinitions'] == [] for row in rows))

    def test_handbook_uses_sense_spelling_and_only_direct_teaching_examples(self):
        rows, counts = self.handbook()
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row['sourceEntry'], 'akeru')
        self.assertEqual(row['sourceSense'], '1')
        self.assertEqual(row['pairs'], [{'form': '空ける', 'reading': 'あける'}])
        self.assertEqual(row['examples'], ['席を空ける。', '箱を空ける。'])
        self.assertNotIn('第三者', json.dumps(row, ensure_ascii=False))
        self.assertEqual(counts['definitionsTotal'], 2)
        self.assertEqual(counts['definitionsExcludedLanguage'], 1)
        self.assertEqual(counts['directExamples'], 2)

    def test_source_hash_is_recomputable_and_covers_english_evidence(self):
        rows, _ = self.wordnet()
        for row in rows:
            without_hash = {key: value for key, value in row.items() if key != 'sourceHash'}
            expected = hashlib.sha256(json.dumps(
                without_hash, ensure_ascii=False, sort_keys=True,
                separators=(',', ':')).encode('utf-8')).hexdigest()
            self.assertEqual(row['sourceHash'], expected)
            changed = copy.deepcopy(row)
            changed['englishDefinitions'].append('different evidence')
            self.assertNotEqual(js.canonical_hash(changed), row['sourceHash'])

    def test_lmf_ignores_external_dtd_and_rejects_unexpanded_entities(self):
        external_dtd = lmf('', doctype='<!DOCTYPE LexicalResource SYSTEM '
                           '"https://example.invalid/unavailable.dtd">')
        self.assertEqual(js._read_lmf(
            external_dtd, language='ja', lexicon_id='wnja', version='2.1')[0], [])
        secret = self.directory / 'secret.txt'
        secret.write_text('must not be read', encoding='utf-8')
        xml = lmf('<Synset id="x"><Definition>&external;</Definition></Synset>',
                  doctype=f'<!DOCTYPE LexicalResource [<!ENTITY external SYSTEM "{secret.as_uri()}">]>')
        with self.assertRaisesRegex(ValueError, 'entities'):
            js._read_lmf(xml, language='ja', lexicon_id='wnja', version='2.1')

    def test_rejects_wrong_lexicon_language_and_dangling_senses(self):
        with self.assertRaisesRegex(ValueError, 'identity or language'):
            self.wordnet(japanese=JAPANESE_XML.replace(b'language="ja"', b'language="en"'))
        with self.assertRaisesRegex(ValueError, 'missing synset'):
            self.wordnet(japanese=JAPANESE_XML.replace(
                b'synset="english-only"', b'synset="does-not-exist"'))

    def test_lmf_keeps_child_fields_and_nested_definition_text(self):
        xml = lmf('''
<Metadata><Ignored>not a lexical record</Ignored></Metadata>
<LexicalEntry id="nested-entry">
 <Lemma writtenForm="食べる" partOfSpeech="v"/>
 <Form writtenForm="タベル" script="kana"/>
 <Sense id="nested-sense" synset="nested-synset"/>
 <Unknown><Definition>Not a synset definition.</Definition></Unknown>
</LexicalEntry>
<Synset id="nested-synset" ili="i1">
 <Definition>食物を<Emphasis>口に</Emphasis>入れる。</Definition>
 <Definition language="en">eat <Emphasis>food</Emphasis></Definition>
 <Example>ご飯を<Emphasis>食べる</Emphasis>。</Example>
 <Unknown><Example>Not a direct example.</Example></Unknown>
</Synset>''')
        entries, synsets, counts = js._read_lmf(
            xml, language='ja', lexicon_id='wnja', version='2.1')
        self.assertEqual(entries, [{
            'id': 'nested-entry', 'lemma': '食べる', 'forms': ['タベル', '食べる'],
            'pairs': [{'form': 'タベル', 'reading': 'たべる'},
                      {'form': '食べる', 'reading': 'たべる'}],
            'pos': 'v', 'senses': [('nested-sense', 'nested-synset')],
        }])
        self.assertEqual(synsets, {'nested-synset': {
            'ili': 'i1', 'definitions': ['食物を口に入れる。'],
            'examples': ['ご飯を食べる。'],
        }})
        self.assertEqual(counts, {'definitionsTotal': 2, 'definitions:ja': 1,
                                 'definitions:en': 1, 'entries': 1,
                                 'synsets': 1, 'senses': 1})

    def test_lmf_rejects_missing_duplicate_and_nested_lexicons(self):
        lexicon = b'<Lexicon id="wnja" language="ja" version="2.1"/>'
        for xml in (
            b'<LexicalResource><Ignored/></LexicalResource>',
            b'<LexicalResource>' + lexicon + lexicon + b'</LexicalResource>',
            lmf(lexicon.decode()),
        ):
            with self.subTest(xml=xml):
                with self.assertRaisesRegex(ValueError, 'exactly one'):
                    js._read_lmf(xml, language='ja', lexicon_id='wnja', version='2.1')

    def test_lmf_rejects_identity_changes_in_later_lexicon(self):
        for attribute, old, new in (
            ('id', 'wnja', 'different'),
            ('version', '2.1', 'different'),
            ('language', 'ja', 'en'),
        ):
            extra = '<Lexicon id="wnja" language="ja" version="2.1"/>'
            extra = extra.replace(f'{attribute}="{old}"', f'{attribute}="{new}"')
            with self.subTest(attribute=attribute):
                with self.assertRaisesRegex(ValueError, 'identity or language'):
                    js._read_lmf(lmf(extra), language='ja', lexicon_id='wnja', version='2.1')

    def test_lmf_rejects_malformed_xml_after_last_relevant_element(self):
        # A large ignored tail must still be fully parsed, including XML after
        # the final selected element and beyond the initial parser read buffer.
        xml = lmf('').removesuffix(b'</LexicalResource>')
        xml += b'<Ignored>' + b'x' * 65536 + b'<Nested></Ignored></LexicalResource>'
        with self.assertRaises(js.ET.XMLSyntaxError):
            js._read_lmf(xml, language='ja', lexicon_id='wnja', version='2.1')

    def test_lmf_rejects_entities_inside_nested_text_children(self):
        secret = self.directory / 'nested-secret.txt'
        secret.write_text('must not be read', encoding='utf-8')
        doctype = ('<!DOCTYPE LexicalResource [<!ENTITY external SYSTEM '
                   f'"{secret.as_uri()}">]>')
        for field in ('Definition', 'Example'):
            body = f'<Synset id="x"><{field}><Inline>&external;</Inline></{field}></Synset>'
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, 'entities'):
                    js._read_lmf(lmf(body, doctype=doctype), language='ja',
                                 lexicon_id='wnja', version='2.1')

    def test_zip_traversal_and_symlink_members_are_rejected_without_extraction(self):
        with self.assertRaisesRegex(ValueError, 'unsafe archive member'):
            self.handbook(extra={'../escaped.xml': b'payload'})
        self.assertFalse((self.directory.parent / 'escaped.xml').exists())
        path = self.directory / 'linked.zip'
        with zipfile.ZipFile(path, 'w') as archive:
            link = zipfile.ZipInfo('xml/linked.headword.xml')
            link.create_system = 3
            link.external_attr = (stat.S_IFLNK | 0o777) << 16
            archive.writestr(link, '/outside.xml')
        with self.assertRaisesRegex(ValueError, 'symlink'):
            js._handbook_records(path)

    def test_tar_traversal_and_link_members_are_rejected_without_extraction(self):
        path = self.directory / 'bad.tar.xz'
        spec = {'xmlMember': 'data/source.xml', 'licenseMember': 'data/LICENSE',
                'xmlBytes': len(JAPANESE_XML)}
        make_tar(path, {'../escaped.xml': b'payload'})
        with self.assertRaisesRegex(ValueError, 'unsafe archive member'):
            js._read_tar(path, spec)
        with tarfile.open(path, 'w:xz') as archive:
            link = tarfile.TarInfo('data/source.xml')
            link.type = tarfile.SYMTYPE
            link.linkname = '/outside.xml'
            archive.addfile(link)
        with self.assertRaisesRegex(ValueError, 'non-regular'):
            js._read_tar(path, spec)

    def test_public_api_checks_hashes_and_preserves_complete_license_text(self):
        lock = self.prepare_locked_cache()
        records, credits = js.load_sources(self.directory)
        self.assertEqual(len(records), 3)
        self.assertEqual({credit['id'] for credit in credits}, js.SOURCE_IDS)
        self.assertEqual(credits[0]['licenseText'], 'wordnet full license\n')
        self.assertEqual(credits[1]['licenseText'], 'wordnet_english full license\n')
        self.assertIn('パルデシ', credits[2]['attribution'])
        fields = {'id', 'name', 'version', 'url', 'license', 'licenseUrl',
                  'licenseText', 'attribution', 'modifications'}
        for credit in credits:
            self.assertEqual(set(credit), fields)
            self.assertTrue(all(isinstance(value, str) and value for value in credit.values()))
        path = self.directory / lock['files'][0]['filename']
        data = bytearray(path.read_bytes())
        data[-1] ^= 1
        path.write_bytes(data)
        with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
            js.load_sources(self.directory)

    def test_coverage_forms_preserve_unknown_reading_without_changing_source_hashes(self):
        self.prepare_locked_cache()
        original, credits = js.load_sources(self.directory)
        rows, coverage_credits, forms = js.load_coverage_sources(self.directory)
        self.assertEqual(rows, original)
        self.assertEqual(coverage_credits, credits)
        self.assertEqual(forms['wordnet:unknown-reading:unknown-reading-sense'], ['未知字'])
        self.assertEqual(forms['verb_handbook:akeru:1'], ['空ける'])

    def test_download_verifies_before_publish_and_cleans_partial_files(self):
        lock = self.prepare_locked_cache()
        first = lock['files'][0]
        cache = self.directory / 'download-cache'

        class Response(io.BytesIO):
            def geturl(self):
                return 'https://example.invalid/verified-transport'

        def bad_download(request, timeout):
            return Response(b'x' * first['bytes'])

        with patch.object(js.urllib.request, 'urlopen', side_effect=bad_download):
            with self.assertRaisesRegex(ValueError, 'SHA-256 mismatch'):
                js.download_sources(cache)
        self.assertEqual(list(cache.iterdir()), [])

    def test_download_reuses_verified_files_and_rejects_corrupt_existing_cache(self):
        lock = self.prepare_locked_cache()
        with patch.object(js.urllib.request, 'urlopen') as request:
            result = js.download_sources(self.directory)
            self.assertEqual(len(result), 3)
            request.assert_not_called()
            path = self.directory / lock['files'][0]['filename']
            path.write_bytes(b'bad')
            with self.assertRaisesRegex(ValueError, 'byte length'):
                js.download_sources(self.directory)
            request.assert_not_called()


@unittest.skipUnless(os.environ.get('VOCAB_JA_SOURCE_DIR'),
                     'set VOCAB_JA_SOURCE_DIR to run pinned real-package acceptance')
class RealJapaneseSourceAcceptance(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.records, cls.credits, cls.stats = js._load(os.environ['VOCAB_JA_SOURCE_DIR'])

    def test_real_counts_and_explicit_language_filter(self):
        wordnet = self.stats['wordnet']
        self.assertEqual(wordnet['entries'], 90706)
        self.assertEqual(wordnet['senses'], 148703)
        self.assertEqual(wordnet['definitions:ja'], 67064)
        self.assertEqual(wordnet['definitions:en'], 445)
        self.assertEqual(wordnet['records'], 147969)
        self.assertEqual(wordnet['referencedSynsets'], 57885)
        self.assertEqual(wordnet['referencedSynsetsWithUniqueEnglishILI'], 56849)
        self.assertEqual(wordnet['recordsWithoutExplicitReading'], 1021)
        self.assertEqual(self.stats['verb_handbook']['entries'], 190)
        self.assertEqual(self.stats['verb_handbook']['records'], 2154)
        self.assertEqual(self.stats['verb_handbook']['directExamples'], 13013)

    def test_source_identities_hashes_licenses_and_known_gap(self):
        self.assertEqual(len(self.records), 150123)
        identities = {(row['source'], row['sourceEntry'], row['sourceSense'])
                      for row in self.records}
        self.assertEqual(len(identities), len(self.records))
        for row in self.records:
            self.assertEqual(row['sourceHash'], js.canonical_hash(row))
            self.assertTrue(set(row['pos']) <= {'n', 'v', 'a', 'r'})
            self.assertTrue(row['text'])
            self.assertFalse(any(pair['form'] == '構える' for pair in row['pairs']))
        for credit in self.credits[:2]:
            self.assertIn('Permission to use, copy, modify and', credit['licenseText'])
            self.assertIn('THIS SOFTWARE AND DATABASE IS PROVIDED', credit['licenseText'])


if __name__ == '__main__':
    unittest.main()
