# Comprehensive Japanese JLPT Vocabulary Database

[日本語 (main)](../README.md) | English | [简体中文](README.zh-CN.md)

A Japanese vocabulary database for JLPT N1–N5 and general Japanese learning, with multilingual definitions, sense-linked examples, pitch accent, spaced repetition, and a shared SDK. It is an independent data foundation for learners, educational and research use, and developers building Japanese learning applications.

**[Open the online dictionary and learning site](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/)**

## Features

| Feature | Description |
| --- | --- |
| Vocabulary search | Search by spelling, reading, entry ID, or [Chinese meaning](chinese-search.md); browse by kana, JLPT level, and part of speech. |
| Multilingual definitions | Japanese-first presentation with Chinese and English alternatives; source-traceable sense alignment. |
| Examples and learning notes | Sense-linked Japanese–Chinese examples, usage notes, comparisons, and collocations. |
| Pitch accent | UniDic 2025.12 dictionary-form accents, numeric patterns and mora-level pitch visualization. |
| Study and review | IndexedDB-based learning history, FSRS-6 scheduling, backup, merging and conservative version migration. |
| Integration | Version-pinned shared SDK, verified public JSON shards and a local API. |
| Data quality | Source provenance, SHA-256 integrity checks, independent audits, cache recovery and real-data browser regression tests. |

## Published data

[Review Japanese expressions](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/expression-review.html) with 12,019 draft sentence pairs in Japanese and Simplified Chinese. These AI-assisted drafts await human review. Export feedback locally before closing the page.

**[V3.3.0](v3.3.0.md)** adds semantic search, usage comparisons and topic practice under **Topics**. The standalone thesaurus includes all 895 categories.

**[V3.2.1](v3.2.1.md)** upgrades 12,019 example sentences and 25 dictation prompts to 96 kbps morioki audio. Cloudflare R2 now serves all hosted audio.

**[V3.2.0](v3.2.0.md)** adds 96 kbps morioki playback for all 237,272 distinct selectable dictionary readings. Choose a spelling and reading to hear that variant.

**[V3.1.2](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/releases/tag/v3.1.2)** brings the same playback buttons to your recordings. Replay at normal or slow speed, seek and adjust volume. Recordings stay on the device for the current question.

**[V3.1.1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/releases/tag/v3.1.1)** aligns playback and local audio controls at 44 px. The selected button shows loading, playback, shadowing and retry states. Press it again to stop.

**[V3.1.0](v3.1.0.md)** adds online **morioki** playback for JLPT vocabulary, expressions, 12,019 Japanese examples and 25 dictation prompts. Press Play directly in the browser. Local synthesis remains optional.

**[V3.0.3](v3.0.3.md)** uses **morioki** from AivisSpeech for all pronunciation. Open **Set up local audio** for the local helper and instructions. Reading and transcript options remain available without audio.

**[V3.0.2](v3.0.2.md)** adds 12,019 Japanese–Chinese example pairs under their dictionary senses. These AI-assisted supplements await human review. Compare the two meanings of [耳に入る](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/?entry=2399890).

**[V3.0.1](v3.0.1.md)** speeds up large notebook backups and encrypted file imports. Restore previews keep selections across pages and filters and format full conflict details only when you expand them. Existing backups and learning records remain compatible.

**[V3.0.0](v3.0.0.md)** adds **Encrypted manual transfer**. Move selected progress between browsers using a passphrase-protected file. Bookmarks and personal notes require separate choices. Preview conflicts before importing. No account, upload or automatic sync.

**[V2.8.0](v2.8.0.md)** adds **My vocabulary**. Save words from dictionary or sentence lookup, annotate individual meanings and organize bookmarks into collections. Review is optional. An explicit private export includes notes.

**[V2.7.0](v2.7.0.md)** lets you keep all five JLPT levels and the full dictionary on one device. Switch offline, resume interrupted downloads and verify, repair, update or remove individual packs.

**[V2.6.0](v2.6.0.md)** adds [Exam practice](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/#review/exam) with 100 reading questions in two fixed sets per level. Pick ten minutes or untimed, mark questions for review, retry misses and track raw results locally. Context choices lack documented human review and are excluded.

**[V2.5.0](v2.5.0.md)** adds 25 sentence dictation and shadowing exercises in **Review → Practice**, five per level. Use local morioki playback or read the transcript and follow the written UniDic accent pattern. Recording is optional and temporary.

**[V2.4.0](v2.4.0.md)** distinguishes original dictionary examples from project examples in sentence lookup and comparison. Supplements match the selected sense, spelling and reading. They stay out of context ranking. The editorial report accounts for 84 unresolved cases.

**[V2.3.0](v2.3.0.md)** adds private **Sentence lookup**. Select a Japanese word to check its possible base forms and meanings. Compare related entries, usage restrictions and linked examples. A saved level works offline.

**[V2.2.0](v2.2.0.md)** adds an optional level check, a daily plan and a mastery dashboard in **Learn**. Due reviews, weak words and unfinished lessons come first. Your goal and recent recall set the new vocabulary allowance. Recommendations stay on your device.

**[V2.1.0](v2.1.0.md)** saves lessons across all five levels, scheduled cards and preferences in one local file. Preview changes and choose which conflicts to replace. After a dictionary update, only verified lesson matches can transfer.

**[V2.0.1](v2.0.1.md)** excludes other valid readings of the same spelling from wrong answers in lessons and practice, including offline. Existing course progress carries over.

**[V2.0.0](v2.0.0.md)** adds **Learn**, with 780 guided lessons covering all 7,777 N5–N1 entries. Study examples, check recall and send missed words to review. Resume on the same device with a saved level or transfer a level's progress using a separate lesson backup.

**[V1.19.0](v1.19.0.md)** lets you save the full dictionary or one JLPT level. Updates reuse verified files, and compatible browsers compress saved data. The previous copy stays available until the replacement passes verification.

**[V1.18.0](v1.18.0.md)** adds daily goals, weekly recall trends and targeted practice for difficult cards. Open **Review → Practice** for reading, sentence gaps, listening and pronunciation, or a ten-question JLPT vocabulary drill. Practice scores leave your scheduled reviews unchanged.

**[V1.17.0](v1.17.0.md)** revises 30 Chinese translations and identifies unreviewed AI revisions in search suggestions and results. It adds a Japanese–Chinese example for the financial sense of つなぐ and lets editors filter pitch gaps by the availability of matching UniDic records.

**[V1.16.0](v1.16.0.md)** adds English reverse lookup, live suggestions, Chinese script conversion, tab-local search history and related words by sense.

**[V1.15.0](v1.15.0.md)** adds Chinese meaning search, example coverage by definition language and an offline editorial workspace. The counts below were verified on December 12, 2026 and may change with later snapshots.

| Level | Target entries | Readable senses with examples / total | Coverage |
| --- | ---: | ---: | ---: |
| N1 | 3,054 | 5,387 / 5,390 | 99.94% |
| N2 | 1,737 | 3,232 / 3,240 | 99.75% |
| N3 | 1,648 | 3,901 / 3,916 | 99.62% |
| N4 | 646 | 1,861 / 1,865 | 99.79% |
| N5 | 692 | 2,304 / 2,313 | 99.61% |
| Total | 7,777 | 16,685 / 16,724 | 99.77% |

Every target entry has at least one example; 39 unresolved senses remain in the coverage denominator. Pitch accent is available for 7,152 of 7,777 target entries (approximately 91.96%); 625 missing entries are not filled by guessing. The December 10 batch added 3,279 N3–N5 example pairs and one confirmed historical-sense example for the N2 verb 茹でる.

Project-authored learning notes and examples disclose AI assistance and human-review status. The release recorded zero human-reviewed learning records. JLPT classifications are project learning labels, not an official exhaustive JLPT vocabulary list.

See the [release evidence](../validation/sense-examples-n3-n5-20261210-release.json), [example supplementation report](sense-example-n3-n5-20261210.md) and [pitch-accent documentation](pitch-accent.md).

## Data design

JMdict `ent_seq` is the stable entry identifier; sense, spelling and reading sequence numbers are snapshot-local. XML, DTD entity codes, reading and sense restrictions, and known NG cross-reference attributes are retained. Candidate lookup normalizes NFKC and kana without guessing inflection, homophones, part of speech or sense matches.

Japanese definitions are distributed as separate verifiable shards. Unconfirmed references and matching candidates are not promoted to confirmed senses. Chinese original text, corrections and source bindings are preserved. Published data is integrity-sealed; private research data and learning history remain separate.

[Data model](data-model.md) · [Roadmap](roadmap.md) · [Initial validation](../validation/v1.0.json)

## Quick start

Use Python 3.10 or later. Run from the repository root, placing lawfully obtained source files in `data/raw/` and authorized test samples in `data/private/`.

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
python scripts/vocab.py build data/raw/JMdict_NG.gz data/processed/dictionary.sqlite
python scripts/vocab.py stats data/processed/dictionary.sqlite
python scripts/vocab.py lookup data/processed/dictionary.sqlite 間柄 --reading あいだがら
python scripts/vocab.py lookup data/processed/dictionary.sqlite --id 1215660
python scripts/vocab.py coverage data/processed/dictionary.sqlite data/private/sample.csv
```

For the verified December 6, 2026 NG 1.10 snapshot only, use `--expected-entries 219410` for build and `--expect-c 578 579` for coverage. Do not reuse those assertions for new snapshots. Existing databases are not overwritten by default; `--replace` atomically replaces the database after successful integrity checks. Keep learning history separately and allow adequate temporary disk space.

### Japanese sources and review

```sh
python -m scripts.japanese_sources download --directory data/raw/japanese
python -m scripts.japanese_sources inspect --directory data/raw/japanese
python scripts/catalog.py export data/processed/dictionary.sqlite data/public \
  --examples data/processed/examples.sqlite --tomoshi data/raw/tomoshi.db \
  --japanese-sources data/raw/japanese
python -m scripts.japanese_review queue data/public data/private/japanese-review.json --kind all --limit 200
```

Use `scripts.production_build` for verified production exports and sealing. Local services may load a sealed catalog from the same snapshot with `--japanese-catalog`.

[Japanese definitions](japanese-definitions.md) · [Review batches](japanese-review-batches.md) · [Evaluation methodology](japanese-review-evaluation.md) · [Example coverage](examples.md)

### Web application

The frontend uses React 19, TypeScript and Vite. Node.js 24 is recommended, matching CI.

```sh
cd web
npm ci
npm test
npm run build
npm run dev
```

See the [web guide](v1.6-web.md) for real-data setup and publication boundaries.

## Data sources and licensing

Code is released under the [MIT License](../LICENSE). Third-party dictionaries, corpora, and learning materials retain their own licensing and attribution requirements.

| Source | Purpose and documentation |
| --- | --- |
| JMdict / JMdict examples | EDRDG lexical data and examples. [Official site](https://www.edrdg.org/jmdict/j_jmdict.html), [source archive](https://ftp.edrdg.org/pub/Nihongo/JMdict_NG.gz), [license](https://www.edrdg.org/edrdg/licence.html) |
| Japanese WordNet 2.1 / Basic Verb Handbook | Japanese definitions and source references. [Source notes](japanese-sources.md) |
| Tomoshi | Chinese definitions and notes. [Documentation](chinese.md) |
| BCCWJ | Local LUW/SUW frequency data. [Documentation](frequencies.md) |
| JEV, Shikken, exam evidence | Learning-level and priority references. [Priority](priority.md), [exam evidence](exams.md) |
| UniDic 2025.12 | Dictionary-form pitch accent. [Source, BSD-3-Clause and attribution details](pitch-accent.md) |

Do not commit unauthorized dictionaries, corpora, actual exam questions or private evaluation data. Public Pages distributes only data that passes the permission allowlist and integrity checks. Verify each source's terms before use or redistribution.

## Related projects

- [Japanese vocabulary database](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/)
- [Japanese N1 Immersive Sparring Partner](https://kai987.github.io/Japanese-N1-Immersive-Sparring-Partner/)
- [Japan IT & AI Daily](https://kai987.github.io/japan-it-ai-daily/)

[Shared SDK](shared-sdk.md) · [Cross-project vocabulary registry](cross-project-registry.md) · [Shared review](shared-review.md) · [Integration acceptance](cross-project-acceptance.md)

## Development history and verification

| Version | Documentation |
| --- | --- |
| V1.0 | [Data model](data-model.md) |
| V1.2 | [BCCWJ frequency](frequencies.md) |
| V1.3 | [Exam evidence](exams.md) |
| V1.4 | [Learning priority](priority.md) |
| V1.5 | [Chinese definitions](chinese.md), [AI-assisted source review](chinese-source-review-20261208.md) |
| V1.6 | [Web UI](v1.6-web.md) |
| V1.7 | [Study and review](v1.7-study.md) |
| V1.8–V1.8.9 | [Shared SDK](shared-sdk.md), [Lexical resolution](lexical-resolution.md) |
| V1.9–V1.9.3 | [Japanese definitions](japanese-definitions.md), [Release notes](v1.9.3-release.md), [Learning notes](japanese-learning.md) |
| Subsequent content updates | [N1](sense-example-n1-20261209.md), [N2](sense-example-n2-20261209.md), [N3–N5](sense-example-n3-n5-20261210.md), [Pitch accent](pitch-accent.md) |

The December 11, 2026 CI optimization retained nine build scenarios and eight independent candidate audits. One observed full CI run decreased from 20m58s to 15m43s, including runner scheduling variation; this is not a guaranteed speedup.

[CI acceptance report](ci-inline-assembly-20261211.md) · [GitHub Actions](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions)

## Contributing

Report problems or suggestions via [GitHub Issues](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/issues). Include spelling, reading, sense number, and source when reporting vocabulary content issues. Unverified source matches should remain unresolved rather than be treated as confirmed.

[日本語 (main)](../README.md) | [简体中文](README.zh-CN.md) | [Historical development notes (Chinese)](README.zh-CN.history.md)
