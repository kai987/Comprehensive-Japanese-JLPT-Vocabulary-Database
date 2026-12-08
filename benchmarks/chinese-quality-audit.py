#!/usr/bin/env python3
"""Read-only structural/text audit of an immutable published dictionary catalog.

Usage: python benchmarks/chinese-quality-audit.py --root CATALOG --output REPORTS

CATALOG must contain a sealed manifest/inventory, all 1024 entry shards and the
original Chinese reference sidecar. Every scanned source file is hash-checked.
download-evidence.json is optional; when present, its frozen-source identity and
1025-file download scope are checked too. Prefer REPORTS outside CATALOG.

Scope is the original native/aligned/reference Chinese and note strings. Separate
supplement/revision layers have their own binding checks. Heuristic hits are review
candidates, not confirmed mistranslations. No input files are modified.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import sys
import unicodedata

LEVELS = ('N1', 'N2', 'N3', 'N4', 'N5', 'unclassified')
PLACEHOLDERS = {'todo', 'tbd', 'fixme', 'xxx', 'n/a', 'null', 'none', '待翻译',
                '待补充', '暂无翻译', '未翻译', '翻译中', '占位', '请补充翻译'}
PROSE_KEYS = {'summary', 'note', 'pitfall', 'common', 'recommend', 'description',
              'explanation', 'meaning', 'definition', 'gloss', 'translation',
              'zh', 'zh_cn', 'cn', 'usage', 'formality', 'pivot_formality',
              'register', 'title'}
HTML = re.compile(r'<\s*/?\s*(?:script|iframe|style|div|span|p|br|a|img|table|tr|td|th|ul|ol|li|b|i|strong|em|html|body|h[1-6])\b[^>]*>', re.I)
HTML_ENTITY = re.compile(r'&(?:nbsp|lt|gt|quot|amp|#(?:x[0-9a-fA-F]+|[0-9]+));')
LATIN_WORD = re.compile(r"[A-Za-z]+(?:[-'][A-Za-z]+)*")
EN_FUNCTION_WORDS = {'a', 'an', 'the', 'to', 'of', 'with', 'from', 'for', 'that',
                     'which', 'who', 'is', 'are', 'was', 'were', 'be', 'being',
                     'one', 'ones', 'someone', 'something', 'as', 'and', 'or',
                     'at', 'on', 'in', 'by', 'into', 'not'}
COUNTS = ('entries', 'senses', 'native_chinese_senses', 'native_chinese_glosses',
          'aligned_translation_records', 'aligned_translation_senses',
          'aligned_chinese_glosses', 'entries_with_native_chinese',
          'entries_with_aligned_chinese', 'entries_with_any_sense_chinese',
          'reference_entries', 'reference_records', 'reference_glosses',
          'entries_with_any_chinese_including_references', 'note_records',
          'note_string_leaves', 'note_chinese_prose_fields')


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def dump(value):
    # Preserve readable Chinese while safely reporting any escaped surrogate
    # that happened to be present in an otherwise parseable source JSON file.
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8', 'backslashreplace').decode('utf-8')


def normalized(text):
    return unicodedata.normalize('NFKC', text).strip()


def han(c):
    cp = ord(c)
    return (0x3400 <= cp <= 0x4DBF or 0x4E00 <= cp <= 0x9FFF
            or 0xF900 <= cp <= 0xFAFF or 0x20000 <= cp <= 0x323AF
            or cp == 0x3007)


def kana(c):
    cp = ord(c)
    return 0x3040 <= cp <= 0x30FF or 0xFF66 <= cp <= 0xFF9D


def level_of(entry):
    levels = entry.get('levels', [])
    assigned = [x.get('level') for x in levels if isinstance(x, dict)] if isinstance(levels, list) else []
    return next((l for l in LEVELS if l in assigned), 'unclassified')


def positive_int(value):
    return type(value) is int and value > 0


def leaves(value, path='data', parent_key=None):
    if isinstance(value, str):
        yield path, parent_key, value
    elif isinstance(value, list):
        for i, item in enumerate(value):
            yield from leaves(item, f'{path}[{i}]', parent_key)
    elif isinstance(value, dict):
        for key in sorted(value):
            yield from leaves(value[key], f'{path}.{key}', key)


class Audit:
    def __init__(self, root, out, *, allow_partial=False, max_gloss_chars=500,
                 max_note_chars=2000):
        self.root, self.out = Path(root), Path(out)
        self.allow_partial = allow_partial
        self.max_gloss_chars, self.max_note_chars = max_gloss_chars, max_note_chars
        self.levels = {l: Counter({k: 0 for k in COUNTS}) for l in LEVELS}
        self.totals = Counter({k: 0 for k in COUNTS})
        self.observations = Counter()
        self.text_counts = Counter()
        self.lengths = defaultdict(Counter)
        self.statuses = Counter()
        self.note_tables = Counter()
        self.unique_notes = {}
        self.hard = []
        self.rule_counts = Counter()
        self.risk_levels = Counter()
        self.risk_layers = Counter()
        self.risk_entries = set()
        self.risk_ids = set()
        self.shards = []
        self.entries_seen = set()
        self.refs_seen = set()
        self.references = {}
        self.ref_duplicate_ids = []
        self.risk_n = 0
        self.integrity_errors = []

    def count(self, level, key, n=1):
        self.totals[key] += n
        self.levels[level][key] += n

    def error(self, code, *, entry=None, shard=None, detail=None, evidence=None):
        row = {'classification': 'structural_error', 'code': code}
        if entry is not None:
            row.update(entryId=entry.get('id'), forms=entry.get('forms'),
                       readings=entry.get('readings'), level=level_of(entry))
        if shard is not None:
            row['shard'] = shard
        if detail is not None:
            row['detail'] = detail
        if evidence is not None:
            row['evidence'] = evidence
        self.hard.append(row)

    def risk(self, entry, layer, path, translation, exact_source, reasons, **meta):
        if not reasons:
            return
        reasons = sorted(set(reasons))
        stable = dump([entry.get('id'), layer, path, reasons, translation])
        key = digest(stable.encode('utf-8'))[:24]
        if key in self.risk_ids:
            return
        self.risk_ids.add(key)
        level = level_of(entry)
        row = {'candidateId': key, 'classification': 'needs_review_not_proven_error',
               'entryId': entry.get('id'), 'forms': entry.get('forms', []),
               'readings': entry.get('readings', []), 'level': level,
               'layer': layer, 'path': path, 'reasons': reasons,
               'translation': translation, 'exactSource': exact_source,
               'snapshot': self.manifest['snapshot'], 'version': self.version, **meta}
        self.risk_stream.write(dump(row) + '\n')
        self.risk_n += 1
        self.rule_counts.update(reasons)
        self.risk_levels[level] += 1
        self.risk_layers[layer] += 1
        self.risk_entries.add(entry.get('id'))

    def inspect_text(self, text, *, chinese_expected, kind, source_english=()):
        self.text_counts[kind + '_strings_checked'] += 1
        self.lengths[kind][len(text)] += 1
        reasons = []
        stripped = text.strip()
        is_han = any(han(c) for c in text)
        is_kana = any(kana(c) for c in text)
        if chinese_expected and not is_han:
            self.observations[kind + '_strings_without_han'] += 1
        if '\ufffd' in text:
            reasons.append('unicode_replacement_character')
        if any((ord(c) < 32 and c not in '\n\r\t') or 0xD800 <= ord(c) <= 0xDFFF for c in text):
            reasons.append('invalid_or_control_character')
        if any(x in text for x in ('锟斤拷', 'ï¿½', 'â€™', 'â€œ', 'â€\u009d')):
            reasons.append('possible_mojibake_signature')
        if HTML.search(text):
            reasons.append('possible_embedded_html')
        elif HTML_ENTITY.search(text):
            reasons.append('possible_unrendered_html_entity')
        if len(text) > (self.max_note_chars if kind == 'notes' else self.max_gloss_chars):
            reasons.append('unusually_long_text')
        if chinese_expected:
            if normalized(stripped).casefold().strip('[]{}<>【】') in PLACEHOLDERS:
                reasons.append('possible_placeholder')
            if re.fullmatch(r'[?？]{3,}', stripped):
                reasons.append('possible_placeholder_punctuation')
            # No language model guess: only longer English-only phrases with
            # function words or an exact copy of a substantial source gloss.
            if stripped and not is_han and not is_kana:
                words = LATIN_WORD.findall(stripped)
                ascii_letters = sum(len(w) for w in words)
                substantial = len(words) >= 3 and ascii_letters >= 12
                source_copy = substantial and normalized(stripped).casefold() in {
                    normalized(x).casefold() for x in source_english if isinstance(x, str)}
                english_phrase = (substantial and len(stripped) >= 20
                    and sum(w.lower() in EN_FUNCTION_WORDS for w in words) >= 1)
                if source_copy:
                    reasons.append('possible_untranslated_source_copy')
                elif english_phrase:
                    reasons.append('possible_untranslated_english_phrase')
                elif words:
                    self.observations[kind + '_short_or_name_like_latin_not_flagged'] += 1
            if kind != 'notes':
                parts = [normalized(x) for x in re.split('[;；]', text)]
                duplicated = [x for x, n in Counter(x for x in parts if len(x) >= 2).items() if n > 1]
                if duplicated:
                    reasons.append('repeated_semicolon_segment')
        return reasons

    def glosses(self, entry, layer, records, path, source, *, string_items=False, meta=None):
        if not isinstance(records, list) or not records:
            self.error('missing_or_invalid_chinese_gloss_array', entry=entry,
                       detail=path, evidence=records)
            return []
        valid = []
        seen = set()
        source_english = [g.get('text') for g in source.get('sense', {}).get('glosses', [])
                          if isinstance(g, dict) and g.get('lang') == 'eng']
        for i, item in enumerate(records):
            text = item if string_items else item.get('text') if isinstance(item, dict) else None
            here = f'{path}[{i}]' + ('' if string_items else '.text')
            if not isinstance(text, str) or not text.strip():
                self.error('empty_or_nonstring_chinese_gloss', entry=entry,
                           detail=here, evidence=item)
                continue
            reasons = self.inspect_text(text, chinese_expected=True,
                                        kind=layer, source_english=source_english)
            norm = normalized(text)
            if norm in seen:
                reasons.append('duplicate_gloss_in_same_record')
            seen.add(norm)
            self.risk(entry, layer, here, text, source, reasons, **(meta or {}))
            valid.append(text)
        return valid

    def inspect_entry(self, entry, shard):
        if not isinstance(entry, dict):
            self.error('entry_not_object', shard=shard, evidence=entry)
            return
        eid = entry.get('id')
        if not positive_int(eid):
            self.error('invalid_entry_id', entry=entry, shard=shard)
        elif eid in self.entries_seen:
            self.error('duplicate_entry_id', entry=entry, shard=shard)
        else:
            self.entries_seen.add(eid)
            if eid % 1024 != int(Path(shard).stem):
                self.error('entry_in_wrong_shard', entry=entry, shard=shard)
        level = level_of(entry)
        self.count(level, 'entries')
        senses = entry.get('senses')
        if not isinstance(senses, list):
            self.error('senses_not_array', entry=entry, shard=shard)
            return
        by_sense = {}
        native_senses = set()
        per_sense_texts = defaultdict(list)
        for i, sense in enumerate(senses):
            self.count(level, 'senses')
            if not isinstance(sense, dict) or not positive_int(sense.get('id')):
                self.error('invalid_sense', entry=entry, detail=f'senses[{i}]', evidence=sense)
                continue
            sid = sense['id']
            if sid in by_sense:
                self.error('duplicate_sense_id', entry=entry, detail=sid, evidence=sense)
                continue
            by_sense[sid] = sense
            all_glosses = sense.get('glosses')
            if not isinstance(all_glosses, list):
                self.error('sense_glosses_not_array', entry=entry, detail=sid, evidence=all_glosses)
                continue
            original = [(j, g) for j, g in enumerate(all_glosses) if isinstance(g, dict) and g.get('lang') == 'zho']
            if original:
                self.count(level, 'native_chinese_senses')
                self.count(level, 'native_chinese_glosses', len(original))
                native_senses.add(sid)
                source = {'forms': entry.get('forms', []), 'readings': entry.get('readings', []), 'sense': sense}
                vals = self.glosses(entry, 'native', [g for _, g in original],
                                   f'senses[{i}].chineseGlosses', source,
                                   meta={'masterSense': sid, 'sourceGlossIndices': [j for j, _ in original]})
                per_sense_texts[sid].extend(vals)
        if native_senses:
            self.count(level, 'entries_with_native_chinese')
        aligned_senses = set()
        aligned_sources = set()
        translations = entry.get('translations', [])
        if not isinstance(translations, list):
            self.error('translations_not_array', entry=entry, evidence=translations)
            translations = []
        for i, translation in enumerate(translations):
            self.count(level, 'aligned_translation_records')
            if not isinstance(translation, dict):
                self.error('translation_not_object', entry=entry, evidence=translation)
                continue
            sid = translation.get('master_sense')
            self.statuses['aligned:' + str(translation.get('review_status'))] += 1
            source_id, source_sense = translation.get('source_id'), translation.get('source_sense')
            if source_id != str(eid) or type(source_sense) is not int or source_sense < 0:
                self.error('invalid_aligned_source_identity', entry=entry, evidence=translation)
            else:
                source_key = (source_id, source_sense)
                if source_key in aligned_sources:
                    self.error('duplicate_aligned_source_sense', entry=entry, evidence=translation)
                aligned_sources.add(source_key)
            if not positive_int(sid) or sid not in by_sense:
                self.error('master_sense_missing_or_invalid', entry=entry, evidence=translation)
            else:
                if sid in aligned_senses:
                    self.observations['multiple_source_senses_same_master_sense'] += 1
                aligned_senses.add(sid)
                restrictions = by_sense[sid].get('restrictions', [])
                if any(isinstance(x, dict) and x.get('type') in ('stagr', 'stagk') for x in restrictions):
                    self.error('aligned_translation_targets_restricted_sense', entry=entry,
                               evidence={'translation': translation, 'sense': by_sense[sid]})
            source = {'forms': entry.get('forms', []), 'readings': entry.get('readings', []),
                      'sense': by_sense.get(sid, {}) if positive_int(sid) else {}, 'originalTranslationRecord': translation}
            glosses = translation.get('glosses')
            self.count(level, 'aligned_chinese_glosses', len(glosses) if isinstance(glosses, list) else 0)
            vals = self.glosses(entry, 'aligned', glosses, f'translations[{i}].glosses',
                               source, meta={'masterSense': sid})
            if positive_int(sid):
                per_sense_texts[sid].extend(vals)
        self.count(level, 'aligned_translation_senses', len(aligned_senses))
        if aligned_senses:
            self.count(level, 'entries_with_aligned_chinese')
        any_sense_chinese = bool(native_senses or aligned_senses)
        if any_sense_chinese:
            self.count(level, 'entries_with_any_sense_chinese')
        self.observations['native_aligned_sense_overlaps'] += len(native_senses & aligned_senses)
        cross_sense = defaultdict(set)
        for sid, values in per_sense_texts.items():
            for text in values:
                if len(normalized(text)) >= 10:
                    cross_sense[normalized(text)].add(sid)
        for text, ids in cross_sense.items():
            if len(ids) > 1:
                self.observations['same_translation_repeated_across_senses'] += 1
                self.risk(entry, 'cross_sense', 'senses:' + ','.join(map(str, sorted(ids))), text,
                          {'senses': [by_sense[s] for s in sorted(ids) if s in by_sense]},
                          ['same_translation_multiple_senses'], masterSenses=sorted(ids))

        refs = self.references.get(eid, [])
        if refs:
            self.refs_seen.add(eid)
            self.count(level, 'reference_entries')
        if refs or any_sense_chinese:
            self.count(level, 'entries_with_any_chinese_including_references')
        ref_senses = set()
        for i, ref in enumerate(refs):
            self.count(level, 'reference_records')
            if not isinstance(ref, dict):
                self.error('reference_not_object', entry=entry, evidence=ref)
                continue
            source_sense = ref.get('sourceSense')
            if type(source_sense) is not int or source_sense < 0:
                self.error('invalid_reference_source_sense', entry=entry, evidence=ref)
            elif source_sense in ref_senses:
                self.error('duplicate_reference_source_sense', entry=entry, evidence=ref)
            if type(source_sense) is int:
                ref_senses.add(source_sense)
            status = ref.get('status')
            self.statuses['reference:' + str(status)] += 1
            if status not in ('unmatched', 'ambiguous', 'restricted_review'):
                self.error('invalid_reference_status', entry=entry, evidence=ref)
            candidate = ref.get('candidate')
            if candidate is not None:
                if not isinstance(candidate, dict):
                    self.error('invalid_reference_candidate', entry=entry, evidence=ref)
                else:
                    target = candidate.get('sense')
                    if status != 'unmatched' or not positive_int(target) or target not in by_sense:
                        self.error('invalid_reference_candidate_target', entry=entry, evidence=ref)
                    else:
                        if by_sense[target].get('restrictions'):
                            self.error('reference_candidate_targets_restricted_sense', entry=entry,
                                       evidence={'reference': ref, 'sense': by_sense[target]})
                        if target in aligned_senses or target in native_senses:
                            self.observations['reference_candidate_targets_existing_chinese'] += 1
            source = {'forms': entry.get('forms', []), 'readings': entry.get('readings', []),
                      'senses': senses, 'originalReferenceRecord': ref,
                      'binding': 'unaligned_reference_sourceSense_is_not_masterSense'}
            gs = ref.get('glosses')
            self.count(level, 'reference_glosses', len(gs) if isinstance(gs, list) else 0)
            self.glosses(entry, 'reference', gs, f'chineseReferences[{i}].glosses', source,
                         string_items=True, meta={'sourceSense': source_sense, 'referenceStatus': status})

        notes = entry.get('notes', [])
        if not isinstance(notes, list):
            self.error('notes_not_array', entry=entry, evidence=notes)
            return
        note_ids = set()
        for i, note in enumerate(notes):
            self.count(level, 'note_records')
            if not isinstance(note, dict):
                self.error('note_not_object', entry=entry, evidence=note)
                continue
            table, nid = note.get('source_table'), note.get('id')
            self.note_tables[str(table)] += 1
            self.statuses['note:' + str(note.get('review_status'))] += 1
            nk = (str(table), dump(nid))
            if nk in note_ids:
                self.error('duplicate_note_attachment', entry=entry, evidence=note)
            note_ids.add(nk)
            nh = digest(dump(note).encode('utf-8'))
            if nk in self.unique_notes and self.unique_notes[nk] != nh:
                self.error('same_note_id_has_conflicting_content', entry=entry, evidence=note)
            self.unique_notes[nk] = nh
            chinese_locale = str(note.get('locale', '')).lower().startswith(('zh', 'cn'))
            for path, key, text in leaves(note.get('data')):
                self.count(level, 'note_string_leaves')
                is_prose = chinese_locale and (key in PROSE_KEYS or path == 'data')
                if is_prose:
                    self.count(level, 'note_chinese_prose_fields')
                    if not text.strip():
                        # Empty optional prose may be intentional. It is an
                        # observation, not a structural or semantic error.
                        self.observations['empty_optional_note_prose_fields'] += 1
                reasons = self.inspect_text(text, chinese_expected=is_prose, kind='notes')
                self.risk(entry, 'notes', f'notes[{i}].{path}', text,
                          {'forms': entry.get('forms', []), 'readings': entry.get('readings', []),
                           'senses': senses, 'note': note}, reasons,
                          noteId=nid, noteTable=table, noteLocale=note.get('locale'),
                          chineseProseExpected=is_prose)

    def read_verified(self, relative):
        path = self.root / relative
        proof = self.inventory['files'].get(relative)
        try:
            raw = path.read_bytes()
        except OSError as exc:
            self.integrity_errors.append({'path': relative, 'error': str(exc)})
            return None, None
        actual = {'path': relative, 'bytes': len(raw), 'sha256': digest(raw)}
        actual['verified'] = bool(proof and proof.get('bytes') == len(raw) and proof.get('sha256') == actual['sha256'])
        if not actual['verified']:
            self.integrity_errors.append({'path': relative, 'error': 'integrity_mismatch', 'actual': actual, 'expected': proof})
            return None, actual
        try:
            value = json.loads(raw)
        except (ValueError, UnicodeError) as exc:
            self.integrity_errors.append({'path': relative, 'error': 'invalid_json_or_utf8', 'detail': str(exc)})
            return None, actual
        return value, actual

    def run(self):
        evidence_path = self.root / 'download-evidence.json'
        self.inventory = json.loads((self.root / 'catalog-integrity.json').read_bytes())
        self.manifest, manifest_proof = self.read_verified('manifest.json')
        if self.manifest is None:
            raise RuntimeError('Manifest integrity failed; audit aborted.')
        self.version = self.manifest['version']
        pattern = re.compile(re.escape(self.version) + r'/entries/[0-9]+\.json$')
        expected = sorted((p for p in self.inventory['files'] if pattern.fullmatch(p)),
                          key=lambda p: int(Path(p).stem))
        expected_numbers = {int(Path(p).stem) for p in expected}
        if expected_numbers != set(range(1024)):
            raise RuntimeError('Integrity inventory does not list exactly shards 0 through 1023.')
        actual_paths = {p.relative_to(self.root).as_posix() for p in (self.root / self.version / 'entries').glob('*.json')}
        missing = sorted(set(expected) - actual_paths)
        extra = sorted(actual_paths - set(expected))
        if missing and not self.allow_partial:
            raise RuntimeError(f'{len(missing)} entry shards are missing; full audit refused.')
        evidence = json.loads(evidence_path.read_bytes()) if evidence_path.exists() else None
        inventory_sha = digest((self.root / 'catalog-integrity.json').read_bytes())
        if evidence_path.exists():
            if not isinstance(evidence, dict):
                raise RuntimeError('Download evidence does not match source: invalid object')
            for key, value in [('version', self.version), ('snapshot', self.manifest['snapshot']),
                               ('inventorySha256', inventory_sha), ('verifiedFiles', len(expected) + 1)]:
                if evidence.get(key) != value:
                    raise RuntimeError(f'Download evidence does not match source: {key}')
        self.out.mkdir(parents=True, exist_ok=True)
        risk_path = self.out / 'risk-candidates.jsonl'
        raw_refs, ref_proof = self.read_verified(self.version + '/chinese-references.json')
        if not isinstance(raw_refs, list):
            self.error('references_file_not_array', evidence=raw_refs)
            raw_refs = []
        for row in raw_refs:
            if not isinstance(row, dict) or not positive_int(row.get('id')):
                self.error('invalid_reference_entry', evidence=row)
                continue
            eid = row['id']
            if eid in self.references:
                self.error('duplicate_reference_entry_id', evidence=row)
            refs = row.get('references')
            if not isinstance(refs, list) or not refs:
                self.error('missing_reference_records', evidence=row)
                continue
            self.references.setdefault(eid, []).extend(refs)
        with risk_path.open('w', encoding='utf-8') as self.risk_stream:
            for relative in expected:
                if relative in missing:
                    continue
                entries, proof = self.read_verified(relative)
                if proof:
                    self.shards.append(proof)
                if not isinstance(entries, list):
                    self.error('entry_shard_not_array_or_unreadable', shard=relative)
                    continue
                proof['entryCount'] = len(entries)
                for entry in entries:
                    self.inspect_entry(entry, relative)
        if not missing:
            for eid in sorted(set(self.references) - self.refs_seen):
                self.error('reference_entry_not_in_catalog', evidence={'id': eid, 'references': self.references[eid]})
            if self.totals['entries'] != self.manifest.get('entries'):
                self.error('manifest_entry_count_mismatch', detail={'manifest': self.manifest.get('entries'), 'observed': self.totals['entries']})
            if self.totals['entries_with_aligned_chinese'] != self.manifest.get('chineseCount'):
                self.error('manifest_chinese_entry_count_mismatch', detail={'manifest': self.manifest.get('chineseCount'), 'observed': self.totals['entries_with_aligned_chinese']})
            if self.totals['reference_entries'] != self.manifest.get('chineseReferenceCount'):
                self.error('manifest_reference_entry_count_mismatch', detail={'manifest': self.manifest.get('chineseReferenceCount'), 'observed': self.totals['reference_entries']})
        structural_path = self.out / 'structural-errors.jsonl'
        structural_path.write_text(''.join(dump(x) + '\n' for x in self.hard), encoding='utf-8')
        complete = not missing and len(self.shards) == 1024 and not self.integrity_errors
        report = {
            'auditSchemaVersion': 1,
            'programSha256': digest(Path(__file__).read_bytes()),
            'scope': {'snapshot': self.manifest['snapshot'], 'version': self.version,
                      'catalogCreated': self.manifest.get('created'),
                      'layers': ['native_zho', 'aligned_translations', 'unaligned_chinese_references', 'all_note_string_leaves'],
                      'readOnlyInputs': True, 'semanticAccuracyCertified': False},
            'integrity': {'complete': complete, 'downloadEvidencePresent': evidence is not None,
                          'inventorySha256': inventory_sha, 'manifest': manifest_proof,
                          'references': ref_proof, 'expectedShardCount': 1024,
                          'scannedShardCount': len(self.shards), 'missingShards': missing,
                          'unexpectedShardsNotScanned': extra, 'errors': self.integrity_errors,
                          'shards': self.shards},
            'totals': dict(self.totals), 'levels': {l: dict(self.levels[l]) for l in LEVELS},
            'uniqueNoteRecords': len(self.unique_notes),
            'reviewStatuses': dict(sorted(self.statuses.items())),
            'noteSourceTables': dict(sorted(self.note_tables.items())),
            'textFieldsChecked': dict(sorted(self.text_counts.items())),
            'textLengthDistribution': {k: self.length_summary(v) for k, v in sorted(self.lengths.items())},
            'observationsNotErrors': dict(sorted(self.observations.items())),
            'structuralErrors': {'count': len(self.hard), 'byCode': dict(sorted(Counter(x['code'] for x in self.hard).items())), 'items': self.hard},
            'reviewCandidates': {'count': self.risk_n, 'distinctEntries': len(self.risk_entries),
                                 'byRule': dict(sorted(self.rule_counts.items())),
                                 'byLevel': {l: self.risk_levels[l] for l in LEVELS},
                                 'byLayer': dict(sorted(self.risk_layers.items())),
                                 'classification': 'Heuristic candidates; none counted as confirmed mistranslations.'},
            'rules': {'maxGlossChars': self.max_gloss_chars, 'maxNoteChars': self.max_note_chars,
                      'levelGrouping': 'First assigned level in N1,N2,N3,N4,N5 priority order; otherwise unclassified.',
                      'englishOnly': 'At least 3 Latin words and 12 letters, no Han or kana, and either exact source-copy or >=20 characters with an English function word. Short names/acronyms and ordinary two-word Latin scientific names are not flagged.',
                      'notes': 'All data string leaves checked for encoding/HTML/length. English/placeholder checks only apply to Chinese-locale prose keys, excluding Japanese words/readings/examples/IDs.',
                      'duplicateAcrossSenses': 'Exact NFKC-trimmed Chinese text >=10 characters attached to more than one master sense; review only, legitimate overlap is possible.',
                      'alignment': 'master_sense must exist; distinct source_sense records may share one master sense. The (source_id, source_sense) key must be unique per entry, source_id must equal the entry ID string, and the aligned target cannot have stagr/stagk. Reference sourceSense is not interpreted as a JMdict master sense.',
                      'placeholders': sorted(PLACEHOLDERS)},
            'limitations': [
                'Structural/text screening does not determine translation correctness, completeness, register, subject, negation, or specialist terminology.',
                'Han characters are shared by Chinese and Japanese; Han presence alone does not prove Chinese language or correct translation.',
                'Valid English proper nouns, symbols, acronyms and scientific names are intentionally under-flagged to control false positives.',
                'Reference sourceSense belongs to the source Chinese dictionary; no independent exact English source is available for unaligned references in this sidecar.',
                'Supplement and revision sidecars are outside this original-source text audit; their source binding and output equality are checked separately.',
                'Source note attachments may intentionally repeat across entries; those shared notes are counted separately from distinct note IDs.',
                'Input integrity proves agreement with the frozen supplied inventory, not independent correctness of the original data.'
            ],
            'artifacts': {p.name: {'bytes': p.stat().st_size, 'sha256': digest(p.read_bytes())}
                          for p in (risk_path, structural_path)}
        }
        report_path = self.out / 'full-chinese-audit.json'
        report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', errors='backslashreplace')
        print(json.dumps({'complete': complete, 'shards': len(self.shards),
                          'entries': self.totals['entries'], 'structuralErrors': len(self.hard),
                          'reviewCandidates': self.risk_n, 'report': str(report_path)}, ensure_ascii=False))
        return 0 if complete and not self.hard else 2

    @staticmethod
    def length_summary(counts):
        total = sum(counts.values())
        result = {'strings': total, 'max': max(counts, default=0)}
        for label, percentile in [('p50', .5), ('p95', .95), ('p99', .99)]:
            goal = max(1, int(total * percentile + .999999))
            n = 0
            result[label] = 0
            for length in sorted(counts):
                n += counts[length]
                if n >= goal:
                    result[label] = length
                    break
        return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True,
                        help='Sealed catalog directory containing manifest.json and catalog-integrity.json.')
    parser.add_argument('--output', type=Path, required=True,
                        help='Report directory; preferably outside the immutable catalog directory.')
    parser.add_argument('--allow-partial', action='store_true',
                        help='Allow a diagnostic scan with missing entry shards; incomplete sources are never labeled complete.')
    parser.add_argument('--max-gloss-chars', type=int, default=500)
    parser.add_argument('--max-note-chars', type=int, default=2000)
    args = parser.parse_args()
    try:
        return Audit(args.root, args.output,
                     allow_partial=args.allow_partial,
                     max_gloss_chars=args.max_gloss_chars,
                     max_note_chars=args.max_note_chars).run()
    except (OSError, ValueError, RuntimeError) as exc:
        print('AUDIT NOT COMPLETED: ' + str(exc), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
