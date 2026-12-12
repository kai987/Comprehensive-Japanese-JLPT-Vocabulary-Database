# V2.1.0 acceptance evidence

[PR #97](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/97) merged the unified learning backup into [main](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/740c4203a4a4ceca41be92fb3835b37cc2a06033). The development and merge trees match. This branch adds only evidence to the deployed commit.

| Revision | SHA |
| --- | --- |
| Base | 79f1f04981f1a13312ad99a7585547f7240cb3c7 |
| Development | d07f831ef3a55c08100fa2d647d09aabba44fe05 |
| Merge | 740c4203a4a4ceca41be92fb3835b37cc2a06033 |
| Deployed tree | 8866daee1efdf53047c5518d1191dc27739ccf84 |

## Learning progress

[Local](local/progress-management.json), [hosted CI](ci/progress-management.json) and [live Pages](live/progress-management.json) used disposable Chromium profiles. Their reports match after excluding the site URL. All 11 synthetic checkpoints, including a zero score, two review ratings and six preferences round-tripped. Restoring the same file made zero changes. Preview, cancel, malformed input and a transaction abort preserved the prior data. Only an explicitly selected conflict was replaced. The snapshot fixture transferred one unchanged lesson and kept one changed lesson separate. The online restore test observed no requests during its isolated operations. A fresh browser with only N5 saved restored all five levels while offline.

The [upgrade check](live/upgrade.json) used an existing isolated profile on the real site. Before deployment, V2.0.1 imported and exported synthetic records and downloaded N5. After deployment, V2.1.0 recovered the same lesson and review histories and daily goal online and exported them offline with the same N5 download. The report includes hashes and application asset names. On the [first offline reload](live/initial-offline-reload.json) Chromium served the older shell and V2.0.1 could not open the version 2 database. Reopening online and letting V2.1.0 finish installing before disconnecting resolved it in the same profile. The original data remained intact. No personal data or real learner backups are included.

[Reading accuracy](live/reading-accuracy.json) exercised the four previous regressions and standalone practice. [Guided lessons](live/learning-path.json) checked resume, stale tabs and offline restoration. The [full catalog audit](ci/learning-catalog.json) matched the V2.0.1 baseline. All 4,015 clean-build file proofs matched the previous public inventory. The deployed course lists and reading exclusions matched the checked-in copies exactly. [Public files](live-site.json) records the individual hashes verified on the [actual site](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/).

## Test scope

The production build, strict TypeScript checks, 191 web tests and 10 integration tests passed. Python ran 562 tests with two skips. The [large-deck comparison](local/study-rating.json) uses 2,000 synthetic cards and five runs per version. Browser checks used Chromium with desktop and emulated mobile viewports. Physical phones, native Safari and Firefox were not tested. The transaction abort and settings failure are injected faults, not physical power-loss tests. Keep an updated tab online until the new offline files finish installing.

## Cross-project validation

The [first run](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48990598963) found a mismatch between the V1.8.9 consumer pins and the deployed SDK. The final head retains the original 4,125-occurrence audit and checks SDK files against the corresponding historical and deployed releases. The public learning sites rotated out the old 検証する review panel. Its original identity is checked separately. Both live sites exercise the same strict rule with a shared 派生する review panel. The [live handoff](live/cross-project-live-smoke.json) reloaded the original N1 status, compared the persisted history and reimported the isolated card with explicit confirmation. The [lexical smoke test](live/cross-project-lexical-live-smoke.json) verified 12 checks. No changes were made to the two companion repositories.

## Workflows

The PR checks were rerun at d07f831ef3a55c08100fa2d647d09aabba44fe05 after the initial cross-project failure. The PR-only Pages validation passed. The three publishing jobs run only on main. The merged commit passed both main CI workflows and Pages deployment.

### Pull request

- [Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599514)
- [Cross-project vocabulary registry](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599484)
- [Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599502)
- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599556)
- [SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599536)
- [Verified catalog transport integration](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599492)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599635)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48991599507)

## Main and Pages

- [Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48993972703)
- [Vocabulary infrastructure CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48993972623)
- [Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/48993972665)

The [deployment](deployment.json), [PR](pr-gate.json) and [main](main-gate.json) records include commit-specific links. [Reproduction steps](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/740c4203a4a4ceca41be92fb3835b37cc2a06033/docs/v2.1.0.md) use the synthetic V2.0.1 fixture.
