# V3.0.1 · Faster learning backups

[Live app](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/#review) · [Patch notes and benchmark](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/95df52684dd8489b5e743a3a360e8418328af39e/docs/v3.0.1.md) · [PR #107](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/107) · [Checks](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/107/checks)

This patch validates a serialized backup once for export and recheck, validates the decoded encrypted payload directly and indexes restore counts and row positions. It leaves the course identity, FSRS engine, cryptographic policy and backup formats intact.

## Performance and compatibility

| Synthetic operation | V3.0.0 | V3.0.1 | Time reduction |
| --- | ---: | ---: | ---: |
| Notebook validation | 53.30 ms | 19.96 ms | 62.6% |
| JSON backup | 112.17 ms | 76.33 ms | 32.0% |
| Encrypted export | 300.19 ms | 177.08 ms | 41.0% |
| Decrypt and validate | 195.73 ms | 143.16 ms | 26.9% |

Run `node --experimental-strip-types tests/measure-backups.mjs` in `web` with Node 24 and the locked dependencies. The [measurement record](performance.json) includes three medians per version, each based on nine trials after two warmups with 5,000 bookmarks and 780 checkpoints. Results cover local computation on one machine. Browser rendering and storage are excluded.

Both JSON variants and four decrypted payload variants were byte-identical. All eight cross-version reads succeeded. Filtered UI checks used 5,000 synthetic rows and 2,500 conflicts in each engine at 375 CSS px. Only the two chosen records changed, even after changing pages and confirming from a filter with no visible results. Comparison details were formatted only while expanded. The network probes found no transfer of private data.

## Source and deployment

| Record | Revision |
| --- | --- |
| V3.0.0 baseline | [f94e9fd3b9facdc99782e591868478174eb1810c](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/f94e9fd3b9facdc99782e591868478174eb1810c) |
| [Development branch](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/perf/v3.0.1-learning-backups) | [5688c71debdcdd717f94226fa835e77948225ca7](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/5688c71debdcdd717f94226fa835e77948225ca7) |
| Merged main | [95df52684dd8489b5e743a3a360e8418328af39e](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/95df52684dd8489b5e743a3a360e8418328af39e) |
| [Acceptance branch](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/archive/v3.0.1-acceptance) | Evidence commit directly descended from the merge above |
| [Pages deployment 8507419989](https://api.github.com/repos/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/deployments/8507419989) | [Successful deployment job](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49069167385/job/150939555509) |

- [PR · Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49068094289)
- [PR · Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49068094230)
- [PR · Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49068094231)
- [Main · Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49069167457)
- [Main · Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49069167385)

All 5 applicable PR checks passed. The existing production workflow marked 5 unselected jobs as skipped. The [route decision](verified-route.json) records the applicable checks. The tested code tree was identical to the merge tree. The [first run](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49067824809) caught a package script change. Removing that shortcut restored the original package scripts. All 28 app files matched the initial build byte for byte. CI was rerun on the final head. On main, web, catalog, frontend and deploy succeeded. The Pages validate job runs only on pull requests. The 4,016 dictionary files rebuilt by Pages matched the V3.0.0 baseline and the PR catalog byte for byte. All 331 level pack files rebuilt from the PR catalog matched the baseline. The public-site receipt lists 171 file checksums. The shell, the inventory and the exam evidence were checked against the release candidate.

## Acceptance with isolated synthetic profiles

- 256 web tests and 570 Python tests passed. The source checksums and browser reports identify the exact build and coverage.
- Local and deployed browser runs each used Chromium → Firefox, Firefox → WebKit and WebKit → Chromium, online and offline. Each destination created a fresh file for the return journey. CI also used two separate Chromium profiles.
- Each route covered five levels, 5,000 bookmarks, four distinct sense notes, review histories, recomputed mastery and plan, opt-in boundaries, identical retries and exam isolation. Probes covered incorrect passphrases, tampering, unsupported or oversized files, stale preview, rollback, divergent histories, inert markup and missing cryptography.
- During V3.0.0 setup the full public download stalled. Resuming through the app recovered from an HTTP 503 and reused 3,923 verified files. Existing V3.0.0 profiles retained progress, notebook identities and exam recovery through application updates, partial downloads and interrupted replacement. All five level packs and the full dictionary were exercised. Rapid answer and flag recovery passed 10/10 on both local and public builds. The local Chromium clock ran for 602183 ms with a frozen offline tab and one submission capped at 600 seconds.
- 7,777 course identities, 780 lessons, 100 reading items, 25 dictation prompts, 10,924 written accent patterns and 19 search fixtures were checked. The first live run failed to read the catalog during the cold fixture. The exact cause was unconfirmed. The full suite passed on rerun, and three fresh browsers independently returned the expected entry and sense. In all three engines on the deployed UI at 390 CSS px, N1 即使 returned 仮令 (たとえ) first and excluded 立即使用. Existing example labels and ranking behavior were retained.

## Reproduce and interpret

Use the merged commit, its pinned catalog and a disposable browser profile. Run the commands in the [guide](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/95df52684dd8489b5e743a3a360e8418328af39e/docs/v3.0.0.md#acceptance) with the all-engine option. Use the production workflow for catalog and browser checks. Verify this directory from its root with `shasum -a 256 -c SHA256SUMS`. The release receipts identify the exact head, test merge, final merge, deployment, source files and artifact digests.

Evidence includes only aggregate results, public identifiers, checksums and workflow receipts. There are no transfer files, secret material, browser profiles or learner contents. Browser and touch checks at 320, 375, 390, 430 and 768 CSS px were emulated. No physical device, live microphone, audible speech or independent cryptographic audit was involved. File protection is limited to the manual handoff. Device storage and existing JSON backups have separate exposure. A working cached app is required offline. The payload limit is 16 MiB.
