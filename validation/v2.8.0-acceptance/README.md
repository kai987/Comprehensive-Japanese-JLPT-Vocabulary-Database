# V2.8.0 Personal Vocabulary

[Public dictionary](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/) · [PR #105](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/105) · [Development](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/feat/v2.8.0-personal-vocabulary) · [Evidence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/archive/v2.8.0-acceptance/validation/v2.8.0-acceptance) · [Pages deployment](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49043255182/job/150854833491)

| Revision | SHA |
| --- | --- |
| Accepted V2.7.0 base | [4637808762b77017f637f490032040340be866b1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/4637808762b77017f637f490032040340be866b1) |
| Development head | [f175303fc31495a9c4883b86425f72c469004338](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/f175303fc31495a9c4883b86425f72c469004338) |
| PR test merge | [62705467ebd01699d4d572ea0cf7e01e4dfbe5c4](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/62705467ebd01699d4d572ea0cf7e01e4dfbe5c4) |
| Main merge and archive parent | [d78a9713ddb5281bbc0492ff504c7434eab43eb2](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/d78a9713ddb5281bbc0492ff504c7434eab43eb2) |
| Tested tree | f20ef25a0b30bff088bd1ce663719ee32853c82e |

[Machine-readable record](acceptance.json) · [PR checks](exact-pr-checks.json) · [Main checks](main-gate.json) · [Pages status](deployment.json) · [Published file hashes](live-site.json)

- PR · [Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49041236336)
- PR · [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49041236333)
- PR · [SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49041236339)
- PR · [Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49041236345)
- Main · [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49043255092)
- Main · [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49043255182)

## Acceptance

[Before and after](notebook-evidence.json) · [Release guide](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/d78a9713ddb5281bbc0492ff504c7434eab43eb2/docs/v2.8.0.md) · [Blank mobile editor](live/notebook-empty-375.png)

- The [Chromium](live/notebook-chromium.json), [Firefox](live/notebook-firefox.json) and [WebKit](live/notebook-webkit.json) reports cover independent saving, literal text, collections, filters, sense migration, conflicts, interrupted writes, opt-in review and privacy. The four meanings of 掛ける remained distinct across synthetic reordering. UI checks measure rendered editor and notebook controls at 320, 375, 390, 430 and 768 CSS px.
- With [5,000 synthetic bookmarks](live/notebook-scale-chromium.json) each engine searched across 250 pages. The existing card library reached page eight of 150 cards without generating bookmarks. The slowest of thirty public timed searches was 13 ms on this host. The tests recorded no outgoing requests during the measured private operations. Only counts, checks and timings are retained.
- [Notebook offline continuity](live/notebook-offline.json) includes a disposable six-dictionary profile and a missing entry. Removing every test dictionary retained six records, while review creation was unavailable. During development a retained online header caused an incorrect availability display. The final build requires an installed compatible pack for offline use.
- [V2.7.0 archive](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/dca319e8ed6ca3bd7b3e3d3a15e141f145d09f87/validation/v2.7.0-acceptance) documents the earlier local progress and offline behavior. The database version and FSRS engine stay unchanged. The readable, unencrypted private backup requires an explicit action. Standard exports exclude notebook data.

- [Local checks](local/acceptance.json) include the repeat build and SHA-256 of each shell file. [Production transfer](ci/exact-recheck.json) compares every catalog and level file to the prior snapshot. [Pages](live-site.json) matched 169 responses, including the shell, manifests, pronunciation data and published question shards.
- [All six packs](live/six-packs.json) survived offline browser restarts. Removing the full catalog left five independent levels and exam history. [Recovery](live/offline-recovery.json) covers cancellation during verification, installation, transfer, readback and worker confirmation, competing tabs, failed writes, quota errors, interrupted publication and repair of exactly three damaged blocks. Controlled faults affect only disposable profiles.
- [Earlier shell](interrupted-upgrade.json), [V2.7.0 single pack](continuity/public-after.json), [full](continuity/public-full-after.json) and [partial](continuity/public-partial-after.json) profiles retain checkpoints, scores, review cards and settings. [Resuming a different level](continuity/public-recovery.json) preserves history and limits explanations to available evidence. [Synthetic snapshot transition](local/version-transition.json) rejects a wrong source inventory and reuses unchanged files. [Network simulation](local/connectivity.json) covers a misleading online flag, delays, mixed responses and a mismatched shell.
- [Ten rapid reloads](live/rapid-reloads.json) and [the ten-minute wall-clock test](local/wall-clock.json) cover answer and flag recovery, suspension, network change and a single submission. [All 100 readings](evidence/exam-catalog.json) were exercised [online](live/examination-online.json), [in packs](live/examination-packs.json) and [in the full offline catalog](live/examination-full.json). Zero scored context choices. The local exam history remains outside the learning backup.
- [Course identities](evidence/course.json) cover 7,777 words and 780 lessons. [Backup](live/progress-management.json), [mastery and explicit FSRS changes](live/adaptive-learning.json), [19 search fixtures](live/contextual-search.json), [example provenance](live/example-evidence.json), [10,924 written accent patterns](live/pitch-accent-browser.json) and [25 dictations](live/listening-packs.json) retain prior boundaries. See [the V2.7.0 archive](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/dca319e8ed6ca3bd7b3e3d3a15e141f145d09f87/validation/v2.7.0-acceptance) for the previous acceptance.
- JMdict © EDRDG, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). See [item credits and restrictions](evidence/permissions.json), [dictation evidence](evidence/dictation-evidence.json) and [project notices](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/d78a9713ddb5281bbc0492ff504c7434eab43eb2/licenses). No new recordings, exam material or human approvals were added.

## Offline startup

Fresh navigation to the first visible dictionary result with all five levels installed. Each engine used a running headless browser with synthetic touch input and a 390 × 844 viewport. The network was disabled. Each range covers five observations, one per selected level.

| Build | Browser | Range in ms | At most 3,000 ms |
| --- | --- | ---: | ---: |
| Local | chromium 156.0.8078.4 | 53–61 | 5/5 |
| Local | webkit 27.2 | 62–120 | 5/5 |
| Local | firefox 157.0 | 139–175 | 5/5 |
| Pages | chromium 156.0.8078.4 | 45–60 | 5/5 |
| Pages | webkit 27.2 | 55–126 | 5/5 |
| Pages | firefox 157.0 | 143–163 | 5/5 |

A separate offline Chromium process started from a persistent synthetic six-pack profile. Times include browser launch. The OS file cache stayed intact.

- Local N1 309 ms, full 1050 ms, N5 314 ms
- Pages N1 315 ms, full 983 ms, N5 269 ms

[WebKit repeats](local/webkit-recheck.json) include three temporary profiles and a persistent one with all five levels installed. [Mobile checks](live/offline-library-chromium.json) measure 44 × 44 CSS px or larger for the tested controls at 320, 375, 390, 430 and 768 px. Measurements are host-specific. No physical phone, real device eviction, microphone or audible playback was tested. Old offline code cannot update until it reconnects. A device with no working shell needs a connection to reopen the site.

See [reproduction](REPRODUCE.md) and [SHA256SUMS](SHA256SUMS). The archive contains only synthetic results and public evidence.
