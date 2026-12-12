# V2.4.0 acceptance

[PR #100](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/100) delivered [Vocabulary Quality and Evidence Review](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/6293ca99230b988a78aaedeadb64a2ae38ec3eba/docs/v2.4.0.md) to the [public dictionary](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/). The development and merge trees match. The [archive branch](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/archive/v2.4.0-acceptance/validation/v2.4.0-acceptance) adds evidence only to the merge.

| Revision | SHA |
| --- | --- |
| [Base](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/d41c53174c1b6436456b835f6335d51c903cfe51) | d41c53174c1b6436456b835f6335d51c903cfe51 |
| [Development branch](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/feat/v2.4.0-vocabulary-quality) | [a8ce35ddca558cd4c397d9e01a57f2dfcc431cb9](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/a8ce35ddca558cd4c397d9e01a57f2dfcc431cb9) |
| [Merged and deployed](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/6293ca99230b988a78aaedeadb64a2ae38ec3eba) | 6293ca99230b988a78aaedeadb64a2ae38ec3eba |
| Deployed tree | f65e5a8f1628f508c727f1f2322c9042b21acda5 |

## Evidence and publication limits

The [original catalog](baseline/quality.json) and [deployed build](ci/candidate-quality.json) have the same source snapshot and coverage. The build ID changed from 9db8161e03fce9f11220 to 869eb6e668e38e1ab4ab because producer fingerprints include editorial scripts. The manifest differs only by version. All 4,014 versioned file proofs agree by logical path. [Equivalence](ci/equivalence.json) · [Release lock](ci/transfer/catalog-lock.json) · [File checks on Pages](live-site.json)

| Measure | Before | After |
| --- | ---: | ---: |
| Readable JLPT senses with examples | 16,685 / 16,724 | 16,685 / 16,724 |
| Core only / project only / both | 9,565 / 7,090 / 30 | 9,565 / 7,090 / 30 |
| Missing example senses | 39 | 39 |
| Entries with dictionary-form pitch | 7,152 / 7,777 | 7,152 / 7,777 |
| Missing UniDic pair / unresolved class | 580 / 45 | 580 / 45 |
| Unreviewed JLPT learning notes | 7,120 | 7,120 |
| Project examples eligible for contextual display | 0 | 7,120 |

The [baseline register](baseline/v2.4.0-evidence.json) accounts for each missing example and each unresolved UniDic match. [Aggregate and source-row evidence](baseline/v2.4.0-quality.json) was reproduced byte for byte. The [release register](ci/candidate-register.json) was generated after rechecking every target and evidence fingerprint against the verified new build. The original inventory binding is rejected against the new catalog. Run `python -m scripts.quality_review "$CATALOG" --frozen-lock ci/transfer/catalog-lock.json --audit ci/candidate-register.json` from an environment with the merged repository on PYTHONPATH, using this directory as the working directory and a complete copy of the release catalog. All case records match exactly. No draft or receipt is transferred. There were no private decisions, permission grants, approvals or new dictionary records in this release.

The 13 priority example gaps involve 9 N5 and 4 N4 senses. The seven priority pitch cases involve 4 N5 and 3 N4 entries. The other 64 have individual classifications. All remain pending. The UniDic record values in the audit are source candidates only. Their grammar does not establish the requested sense bindings. No values were guessed for the other 580 entries. Historical research links are supplied for follow-up, without claiming independent human review. See [source notices](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/6293ca99230b988a78aaedeadb64a2ae38ec3eba/licenses/unidic-2025.12), [example policy](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/6293ca99230b988a78aaedeadb64a2ae38ec3eba/docs/examples.md) and [supplement attribution](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/6293ca99230b988a78aaedeadb64a2ae38ec3eba/docs/japanese-learning.md).

## Browser and catalog checks

The [application selector audit](ci/quality-catalog.json) checked 16,633 exact spelling, reading and sense combinations. It excluded 4,402 combinations that the parent definition allowed beyond the note's scope. For 上手 the comparison displays the specific reading on the study example. The alternate reading cannot borrow it. The catalog contains no human-reviewed study examples to demonstrate. No synthetic authority was added to the site.

[Before](baseline/example-evidence.json) · [Local](local/example-evidence.json) · [Hosted CI](ci/example-evidence.json) · [Public site](live/example-evidence.json) · [Source badges](live/example-both.png) · [Reading comparison](live/example-compare.png) · [Related entries](live/example-related.png) · [Mobile](live/example-mobile.png)

The new checks compare order, sense IDs and clues on the same four inputs against the previous application. Original and project example sections are separate. The financial and Go meanings of 繋ぐ stayed separate, and a matching phrase from a study note left the interpretation uncertain. [Damaged material](local/layer-recovery.json) was hidden in an isolated fault test until a successful retry. Core evidence and rankings remained available.

All [19 prior fixtures](live/contextual-search.json) passed, including the four かける contexts, はし, だべもの and だべる. [Chinese lookup](live/chinese-search-browser.json) and [multilingual lookup](live/multilingual-search.json) retained 即使, 學習, even if and Japanese conjugations. The [V2.3.0 public report](baseline/contextual-search.json) matches the live results except for the build identifier. The private input marker was absent from observed requests, console output and history. These are targeted checks, with no claim of general linguistic accuracy.

## Upgrades and learner state

- A [V2.3.0 interrupted update](local/interrupted-upgrade.json) reopened the original shell offline with unchanged backup and pack. A [delayed V2.0.1 update](local/blocked-upgrade.json) retained both version 1 databases until refresh.
- A [V2.3.0 profile from Pages](live/upgrade-from-2.3.0.json) reopened offline after updating, with matching lesson and review digests, goal and N5 pack. Canceling the update after three files preserved the old dictionary. Resuming installed the new pack with the same backup hash on the [local candidate](local/pack-recovery.json) and [public site](live/pack-recovery.json).
- All N5–N1 packs were installed separately and reloaded offline. A separate [full dictionary downloaded through Pages](live/full-offline.json) passed all 19 search cases with the network disabled. The verified inventory, original source, project example fingerprint and exported progress matched. The [full search](local/release-full-search.json) and [full supplementary display](local/release-full-examples.json) ran offline against the restored CI catalog, in addition to the [pinned baseline](local/full-search.json). The [course audit](ci/learning-catalog.json) preserved all 7,777 words, 780 lessons and five course keys. [Guided learning](live/learning-path.json), [reading accuracy](live/reading-accuracy.json), [daily plans](live/adaptive-learning.json), [legacy restore](live/progress-management.json) and [V2.1.0 import](live/import-v210.json) passed.
- Tests used disposable synthetic records only. The [summary](acceptance.json) includes 212 web tests, 568 Python tests, 10 integration tests, strict TypeScript, production build and offline editor acceptance. Chromium was tested at desktop and mobile widths. Physical devices, Safari and Firefox were outside this run.

### [Pull request CI](pr-gate.json)

- [Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49008977329)
- [Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49008977332)
- [SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49008977399)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49008977265)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49008977327)

### [Main CI](main-gate.json)

- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49011334983)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49011334829)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49011334806)

[Pages deployment job](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49011334983/job/150751388932) · [Deployment receipt](deployment.json) · [Acceptance metadata](acceptance.json)

Verify the public evidence files in this directory with `shasum -a 256 -c SHA256SUMS`.
