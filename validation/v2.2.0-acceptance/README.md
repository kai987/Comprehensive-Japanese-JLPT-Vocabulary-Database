# V2.2.0 acceptance

[PR #98](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/98) delivered adaptive learning and personalized daily plans to [Learn](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/#learn). The development and merge trees match. This branch adds only acceptance evidence to the deployed revision.

| Revision | SHA |
| --- | --- |
| Base | 740c4203a4a4ceca41be92fb3835b37cc2a06033 |
| Development | 46b88bcaa4a0c15c23ee1aea82f02277b53e3763 |
| Merge | dc18f29f7f6f1c277a3f0c623369ecbd6cd1ae63 |
| Deployed tree | ac9e7ec453999974b50cba5a715f46c6097ef818 |

## Daily plan and mastery

The [local](local/adaptive-learning.json), [CI](ci/adaptive-learning.json) and [public](live/adaptive-learning.json) reports match apart from the URL. At a fixed instant in Tokyo, due reviews, mistakes, unfinished lessons and new words appeared in order. Reloading reproduced the plan. Skipping or finishing placement preserved the learner's records and selected level. Revealing an answer left progress intact. One explicit Good rating changed exactly one history. Reducing the goal from eight to three then left two slots.

The [workload and placement checks](live/pace-and-placement.json) used three isolated profiles. At a goal of eight, low recall allowed two new words, limited history allowed four and strong recall allowed eight. An unverified card stayed out of each plan. A weak card that was not yet due offered practice without rating controls. Keyboard tests answered all 20 questions in English, Japanese and Chinese at 360 CSS pixels. Only an explicit choice switched to N1. [Daily plan](live/daily-plan.png) · [Mastery](live/mastery-mobile.png) · [Level check](live/placement-mobile.png)

All five levels opened online and after an offline reload with the corresponding dictionary installed. The [catalog audit](ci/learning-catalog.json) matched the V2.0.1 result across 7,777 words and 780 lessons. The audit also checked placement alternatives, entries and signatures against the full dictionary. [Reading checks](live/reading-accuracy.json) exercised 朝, 一, 子 and 乙 and standalone practice. [Guided study](live/learning-path.json) covered lesson continuity, stale tabs and offline restoration.

## Progress and offline recovery

A [V2.1.0 backup](live/import-v210.json) exported from the public app before deployment restored on the updated site in fresh online and offline profiles. The 11 synthetic checkpoints across five levels, best scores, review history, schedule, course keys and six settings matched. The [restore regression](live/progress-management.json) checked V2.0.1 files, duplicate imports, canceled and interrupted writes, corrupt input, conflict choices and verified transfers. No learner profiles or backup payloads are included.

- The [local V2.0.1 upgrade](local/upgrade-from-2.0.1.json) delayed the new worker. Both original databases [remained at version 1](local/blocked-upgrade.json) until the user reconnected and refreshed. The [offline notice](local/reconnect.png) disabled refresh until reconnection.
- The [local V2.1.0 upgrade](local/upgrade-from-2.1.0.json) and [live V2.1.0 upgrade](live/upgrade-from-2.1.0.json) started offline, reconnected for the update and reloaded offline again. Checkpoint and review hashes, the goal and the saved N5 dictionary identifier remained unchanged.

A device running only old cached code while offline cannot receive a new prompt. If a newer tab already upgraded the database, the older app may be unable to open it. Reconnect, close stale tabs and refresh while online. Keep site data intact and wait for the offline update to finish before disconnecting.

## Verification

The [acceptance summary](acceptance.json) records 201 web tests, 10 integration tests, strict TypeScript checks and the production build. The first Python run skipped two real-source tests. A second run with the three locked source archives passed all 562. The production build matched all 4,015 catalog file proofs from the prior public inventory. The three generated assets from Pages matched the repository copies byte for byte. The [live comparison](live-site.json) checked 39 URLs including the shell, catalog inventory, all five course lists and saved-level manifests.

All learner data was synthetic. Browser evidence covers Chromium with desktop and emulated mobile widths. Physical phones, assistive technology, Safari and Firefox were outside these checks. Transaction failures and delayed updates were simulated. See the [reproduction instructions](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/dc18f29f7f6f1c277a3f0c623369ecbd6cd1ae63/docs/v2.2.0.md). Run `shasum -a 256 -c SHA256SUMS` in this directory to verify the receipts.

### [Pull request checks](pr-gate.json)

- [Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48997631677)
- [Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48997631702)
- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48997631726)
- [SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48997631744)
- [Verified catalog transport integration](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48997631698)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48997631733)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48997631684)

### [Main checks](main-gate.json)

- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49000102660)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49000102651)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49000102606)

[Deployment receipt](deployment.json) · [Pages deployment job](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49000102660/job/150714818885) · [Merged commit](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/dc18f29f7f6f1c277a3f0c623369ecbd6cd1ae63)
