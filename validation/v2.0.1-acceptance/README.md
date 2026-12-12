# V2.0.1 acceptance archive

[PR #96](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/96) merged into [main](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/79f1f04981f1a13312ad99a7585547f7240cb3c7). The checks used the same source tree as the published merge. This archive adds the verification evidence only.

| Revision | SHA |
| --- | --- |
| Base | c90303307d6b749fc1654530638b5868ce1fb764 |
| Development | 176db61e5682a5284ac658af2cea2593cf7044b7 |
| Merge | 79f1f04981f1a13312ad99a7585547f7240cb3c7 |

## Local checks

All 181 web tests and 10 integration tests passed. Python ran 562 tests with two skips. TypeScript and the production build passed. The six new tests reproduced the previous behavior before the fix. The production-site browser tests passed sequentially after local concurrent requests hit connection resets.

The generated reading index downloaded from the Pages workflow matched the checked-in file byte for byte. The audited source inventory matched all 4,015 files in the clean CI rebuild. The [CI catalog report](ci/learning-catalog.json) matched local output for 219,427 dictionary entries, 7,777 course words, 780 lessons and 6,478 standalone reading prompts. All five V2.0.0 course keys were preserved. [Constructed option pools](forced-pools.json) tested 288 potentially ambiguous alternatives. Their counts describe synthetic challenges, not the frequency of mistakes in a live quiz.

## Pull request checks

- [Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48984590311)
- [Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48984590372)
- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48984590369)
- [SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48984590371)
- [Verified catalog transport integration](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48984590352)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48984590366)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48984590364)

## Main and deployment

- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48987038050)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48987038062)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48987038053)

[Deployment status](deployment.json) and [asset hashes](live-site.json) identify the verified build of the [public site](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/). The [browser smoke test](live/reading-accuracy.json) used real Pages responses for 朝, 一, 子 and 乙 and one five-question N5 practice round. [Lesson testing](live/learning-path.json) included offline resume, stale-tab rejection and backup restore. An isolated Chromium profile retained its V2.0.0 checkpoint, exported lesson backup, review card and downloaded N5 dictionary across deployment. [Upgrade evidence](upgrade.json) records hashes and the offline quiz result. No real learner records are included.

On the first offline reload immediately after the update request, Chromium still used the previous app shell. After waiting online for the new service worker to activate and finish caching the site, the same profile used the new shell offline and displayed the corrected 朝 question with the previously installed N5 data. The dictionary download hash stayed unchanged.

Browser checks used desktop Chromium and mobile viewport emulation. Physical phones, Safari and Firefox were outside this verification. The reading rules cover pairs documented by this dictionary snapshot.
