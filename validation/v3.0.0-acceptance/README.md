# V3.0.0 · Private Cross-Device Learning Continuity

[Live app](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/#review) · [Guide and format](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/f94e9fd3b9facdc99782e591868478174eb1810c/docs/v3.0.0.md) · [PR #106](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/106) · [Checks](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/106/checks)

Learners explicitly download an encrypted file and move it to a second browser. Both the notebook and the additional private note option start off. The app offers no automatic synchronization or passphrase recovery. JSON backups remain separate and readable.

## Source and deployment

| Record | Revision |
| --- | --- |
| V2.8.0 baseline | [d78a9713ddb5281bbc0492ff504c7434eab43eb2](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/d78a9713ddb5281bbc0492ff504c7434eab43eb2) |
| [Development branch](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/feat/v3.0.0-private-manual-transfer) | [56b006c89f5a95ed8141e13a0f8c33f116dc4aa8](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/56b006c89f5a95ed8141e13a0f8c33f116dc4aa8) |
| Merged main | [f94e9fd3b9facdc99782e591868478174eb1810c](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/f94e9fd3b9facdc99782e591868478174eb1810c) |
| [Acceptance branch](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/archive/v3.0.0-acceptance) | Evidence commit directly descended from the merge above |
| [Pages deployment 8504909521](https://api.github.com/repos/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/deployments/8504909521) | [Successful deployment job](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49049022090/job/150873617913) |

- [PR · Production dictionary build equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49046802048)
- [PR · Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49046799336)
- [PR · SDK performance and historical equivalence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49046799344)
- [PR · Catalog memory and browser performance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49046799304)
- [Main · Vocabulary web CI](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49049022086)
- [Main · Public vocabulary Pages](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49049022090)

All 12 PR checks passed. The tested code tree was identical to the merge tree. On main, web, catalog, frontend and deploy succeeded. The Pages validate job runs only on pull requests. The production catalog was compared byte for byte with the V2.8.0 baseline. The public-site receipt lists 171 file checksums. The shell, the inventory and the exam evidence were checked against the release candidate.

## Acceptance with isolated synthetic profiles

- 252 web tests and 570 Python tests passed. The source checksums and browser reports identify the exact build and coverage.
- Local and deployed browser runs each used Chromium → Firefox, Firefox → WebKit and WebKit → Chromium, online and offline. Each destination created a fresh file for the return journey. CI also used two separate Chromium profiles.
- Each route covered five levels, 5,000 bookmarks, four distinct sense notes, review histories, recomputed mastery and plan, opt-in boundaries, identical retries and exam isolation. Probes covered incorrect passphrases, tampering, unsupported or oversized files, stale preview, rollback, divergent histories, inert markup and missing cryptography.
- Existing V2.8.0 profiles retained progress, notebook identities and exam recovery through application updates, partial downloads and interrupted replacement. All five level packs and the full dictionary were exercised. Rapid answer and flag recovery passed 10/10 on both local and public builds. The local Chromium clock ran for 602893 ms with a frozen offline tab and one submission capped at 600 seconds.
- 7,777 course identities, 780 lessons, 100 reading items, 25 dictation prompts, 10,924 written accent patterns and 19 search fixtures were checked. In all three engines on the deployed UI at 390 CSS px, N1 即使 returned 仮令 (たとえ) first and excluded 立即使用. Existing example labels and ranking behavior were retained.

## Reproduce and interpret

Use the merged commit, its pinned catalog and a disposable browser profile. Run the commands in the [guide](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/f94e9fd3b9facdc99782e591868478174eb1810c/docs/v3.0.0.md#acceptance) with the all-engine option. Use the production workflow for catalog and browser checks. Verify this directory from its root with `shasum -a 256 -c SHA256SUMS`. The release receipts identify the exact head, test merge, final merge, deployment, source files and artifact digests.

Evidence includes only aggregate results, public identifiers, checksums and workflow receipts. There are no transfer files, secret material, browser profiles or learner contents. Browser and touch checks at 320, 375, 390, 430 and 768 CSS px were emulated. No physical device, live microphone, audible speech or independent cryptographic audit was involved. File protection is limited to the manual handoff. Device storage and existing JSON backups have separate exposure. A working cached app is required offline. The payload limit is 16 MiB.
