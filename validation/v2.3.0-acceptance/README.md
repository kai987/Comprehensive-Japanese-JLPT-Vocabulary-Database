# V2.3.0 acceptance

[PR #99](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/99) delivered [Intelligent Contextual Search](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/). The tested development and merged trees match. This branch adds only evidence on top of the deployment.

| Revision | SHA |
| --- | --- |
| Base | dc18f29f7f6f1c277a3f0c623369ecbd6cd1ae63 |
| Development | b3f269b37f5494d99e054060fa63f82a90ab561e |
| Merge | d41c53174c1b6436456b835f6335d51c903cfe51 |
| Deployed tree | 0ff5f8c3c021bdf26bebeafa78d9cbcddac8aff7 |

## Before and after

The [fixture set](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/d41c53174c1b6436456b835f6335d51c903cfe51/web/tests/fixtures/context-v230.json) was fixed before implementation. The baseline used the original V2.2.0 search module, the same verified public shards and the same synthetic spans. Expected IDs, spelling and reading pairs, sense glosses and reference example IDs were checked against the sealed catalog. These are regression targets for specific prompts. The counts cannot estimate accuracy on arbitrary Japanese text.

| Check | V2.2.0 | V2.3.0 |
| --- | --- | --- |
| Ordinary search contains the intended entries for selected spans | 9 of 12 | 9 of 12 |
| Ordinary word checks | 6 of 7 | 7 of 7 |
| Separate sentence tool | Unavailable | 9 expected sense suggestions and 3 inconclusive cases with alternatives |

For かけた, the ordinary prefix results are unchanged. The sentence tool also checks plausible dictionary forms. It distinguished wearing glasses, placing a call, spending time and sitting down. Five suggestions had matching phrases in annotated source examples, and four used local usage rules tied to current dictionary glosses. The ambiguous はし retained both 橋 and 箸. [Baseline](baseline/ordinary-v2.2.0.json) · [Current ordinary lookup](baseline/ordinary-v2.3.0.json) · [Comparison](baseline/comparison.json)

## Browser acceptance

[Local](local/contextual-search.json), [hosted CI](ci/contextual-search.json) and [live](live/contextual-search.json) reports match apart from the entry URL. The tests used the real interface in disposable Chromium profiles. The [sense view](live/context-sense.png) distinguishes a source example from a heuristic. The [comparison](live/context-related.png) shows related meanings, different grammatical roles and a missing example. The tests checked reading restrictions for 上手 and disambiguated two occurrences in a single input.

A synthetic paste marker was absent from observed requests, console messages, navigation and exported progress. The private panel left browser history, session and local storage, the study database and unified export unchanged. The ordinary word form retains its own search history and bookmarks. Use the dedicated panel for private text. Online lookups may fetch static dictionary files by number. This check covers application behavior in Chromium, excluding browser extensions, keyboard services and operating-system clipboard history.

[Chinese reverse lookup](live/chinese-search-browser.json) retained 仮令 under N1 and ても under All, with no 立即使用 false positive. [Multilingual search](live/multilingual-search.json) covered Traditional Chinese conversion, English meanings, IME, keyboard selection, Back, recent history and Japanese conjugations. The voicing suggestion for だべもの did not displace the real verb だべる.

## Offline behavior and learner data

- All five level packs opened after a network-disabled reload on the production preview and public site. Lookups remained within each pack. The [full offline dictionary](local/full-offline.json) also passed 12 sentence and 7 ordinary cases on the local production build.
- The [public V2.2.0 profile](live/upgrade-from-2.2.0.json) began offline before reconnecting for the upgrade. Review and lesson hashes, the goal and saved N5 dictionary ID remained unchanged. A second offline reload opened the new search panel. [Local upgrade](local/upgrade-from-2.2.0.json) · [Offline view](live/context-offline.png)
- One early local reload showed the refresh notice. The original profile reopened offline intact. [Timing checks](local/upgrade-timing.json) recorded three successful independent reruns waiting for refresh navigation before disconnecting. In a [delayed V2.0.1 upgrade](local/upgrade-from-2.0.1.json), [both v1 stores](local/blocked-upgrade.json) stayed intact until the user reconnected and refreshed. Wholly offline older code needs a connection to receive an update. Keep site data and wait for installation to finish.
- [Earlier backup formats](live/progress-management.json), [a V2.1.0 export](live/import-v210.json), [adaptive learning](live/adaptive-learning.json), [lesson continuity](live/learning-path.json) and [reading accuracy](live/reading-accuracy.json) passed. The [catalog audit](ci/learning-catalog.json) matched the released baseline across 7,777 words and 780 lessons.

## Verification and limitations

The [summary](acceptance.json) records 208 web tests, 10 integration tests, all 562 Python tests with pinned sources, strict TypeScript checks and the production build. The clean build matched all 4,015 catalog files in the prior public inventory. The generated catalog evidence, course lists and reading exclusions from Pages matched the repository. [Public asset hashes](live-site.json) cover 39 URLs.

The search uses limited local patterns and short left context. Segmentation and candidate ordering can miss valid interpretations. Only source-linked examples are shown. Tests used synthetic records and desktop Chromium, including narrow viewports. Physical phones, Safari, Firefox and assistive technology were outside this acceptance. See the [release notes](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/d41c53174c1b6436456b835f6335d51c903cfe51/docs/v2.3.0.md). Verify the files with `shasum -a 256 -c SHA256SUMS` in this directory.

### [Pull request checks](pr-gate.json)

- [Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49003379478)
- [Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49003379372)
- [SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49003379368)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49003379349)

### [Main checks](main-gate.json)

- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49005306213)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49005306200)

[Deployment receipt](deployment.json) · [Deployment job](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49005306213/job/150732349770) · [Merged commit](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/d41c53174c1b6436456b835f6335d51c903cfe51)
