# V2.7.0 Offline and Mobile Experience

[Public dictionary](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/) · [PR #104](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/104) · [Development](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/feat/v2.7.0-offline-mobile) · [Evidence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/archive/v2.7.0-acceptance/validation/v2.7.0-acceptance) · [Pages deployment](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49036430950/job/150832553956)

| Revision | SHA |
| --- | --- |
| Accepted V2.6.0 base | [97b3e7c684ed4cda45e7823aee56c410aa1d191b](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/97b3e7c684ed4cda45e7823aee56c410aa1d191b) |
| Development head | [d6e17eef6ab3cad1550561cd9009e09e209968d1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/d6e17eef6ab3cad1550561cd9009e09e209968d1) |
| PR test merge | [19776ecc263115bd817c89326b9834d76aef4519](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/19776ecc263115bd817c89326b9834d76aef4519) |
| Main merge and archive parent | [4637808762b77017f637f490032040340be866b1](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/4637808762b77017f637f490032040340be866b1) |
| Tested tree | d0ccd695abc69483e0131c0f08fdad0fdcbd2dde |

[Machine-readable record](acceptance.json) · [PR checks](exact-pr-checks.json) · [Main checks](main-gate.json) · [Pages status](deployment.json) · [Published file hashes](live-site.json)

- PR · [SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49034119188)
- PR · [Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49034119212)
- PR · [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49034119387)
- PR · [Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49034119174)
- Main · [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49036430935)
- Main · [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49036430950)

## Acceptance

The [first browser run](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49031686915/job/150819319318) exposed [14 CSS px of overflow](first-run/ci-320.png) on the PR's initial head. A local DejaVu Sans check reproduced it in [three views](first-run/before-width.json). Narrow navigation tabs now fit the available width, with [zero excess](first-run/after-width.json) at all five widths. The final checks ran against the new head with the original size thresholds.

- [Local checks](local/acceptance.json) include the repeat build and SHA-256 of each shell file. [Production transfer](ci/exact-recheck.json) compares every catalog and level file to the prior snapshot. [Pages](live-site.json) matched 163 responses, including the shell, manifests, pronunciation data and published question shards.
- [All six packs](live/six-packs.json) survived offline browser restarts. Removing the full catalog left five independent levels and exam history. [Recovery](live/offline-recovery.json) covers cancellation during verification, installation, transfer, readback and worker confirmation, competing tabs, failed writes, quota errors, interrupted publication and repair of exactly three damaged blocks. Controlled faults affect only disposable profiles.
- [Earlier shell](interrupted-upgrade.json), [V2.6.0 single pack](continuity/public-after.json), [full](continuity/public-full-after.json) and [partial](continuity/public-partial-after.json) profiles retain checkpoints, scores, review cards and settings. [Resuming a different level](continuity/public-recovery.json) preserves history and limits explanations to available evidence. [Synthetic snapshot transition](local/version-transition.json) rejects a wrong source inventory and reuses unchanged files. [Network simulation](local/connectivity.json) covers a misleading online flag, delays, mixed responses and a mismatched shell.
- [Ten rapid reloads](live/rapid-reloads.json) and [the ten-minute wall-clock test](local/wall-clock.json) cover answer and flag recovery, suspension, network change and a single submission. [All 100 readings](evidence/exam-catalog.json) were exercised [online](live/examination-online.json), [in packs](live/examination-packs.json) and [in the full offline catalog](live/examination-full.json). Zero scored context choices. The local exam history remains outside the learning backup.
- [Course identities](evidence/course.json) cover 7,777 words and 780 lessons. [Backup](live/progress-management.json), [mastery and explicit FSRS changes](live/adaptive-learning.json), [19 search fixtures](live/contextual-search.json), [example provenance](live/example-evidence.json), [10,924 written accent patterns](live/pitch-accent-browser.json) and [25 dictations](live/listening-packs.json) retain prior boundaries. See [the V2.6.0 archive](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/9aa1e7a9fd9c758b3c4bcdd8f080ce487f1020cb/validation/v2.6.0-acceptance) for the original acceptance.
- JMdict © EDRDG, [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/). See [item credits and restrictions](evidence/permissions.json), [dictation evidence](evidence/dictation-evidence.json) and [project notices](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/4637808762b77017f637f490032040340be866b1/licenses). No new recordings, exam material or human approvals were added.

## Offline startup

Fresh navigation to the first visible dictionary result with all five levels installed. Each engine used a running headless browser with synthetic touch input and a 390 × 844 viewport. The network was disabled. Each range covers five observations, one per selected level.

| Build | Browser | Range in ms | At most 3,000 ms |
| --- | --- | ---: | ---: |
| Local | chromium 156.0.8078.4 | 55–105 | 5/5 |
| Local | webkit 27.2 | 57–120 | 5/5 |
| Local | firefox 157.0 | 154–290 | 5/5 |
| Pages | chromium 156.0.8078.4 | 45–61 | 5/5 |
| Pages | webkit 27.2 | 53–121 | 5/5 |
| Pages | firefox 157.0 | 149–156 | 5/5 |

A separate offline Chromium process started from a persistent synthetic six-pack profile. Times include browser launch. The OS file cache stayed intact.

- Local N1 351 ms, full 1010 ms, N5 326 ms
- Pages N1 289 ms, full 998 ms, N5 286 ms

[WebKit repeats](local/webkit-recheck.json) include three temporary profiles and a persistent one after the staging fix. Before that fix the last page-written cache could become unreadable on navigation. [Mobile checks](live/offline-library-chromium.json) measure 44 × 44 CSS px or larger for the tested controls at 320, 375, 390, 430 and 768 px. Measurements are host-specific. No physical phone, real device eviction, microphone or audible playback was tested. Old offline code cannot update until it reconnects. A device with no working shell needs a connection to reopen the site.

See [reproduction](REPRODUCE.md) and [SHA256SUMS](SHA256SUMS). The archive contains only synthetic results and public evidence.
