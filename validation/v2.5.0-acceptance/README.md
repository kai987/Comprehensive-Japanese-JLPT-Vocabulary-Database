# V2.5.0 listening and pronunciation acceptance

[Public practice](https://kai987.github.io/Comprehensive-Japanese-JLPT-Vocabulary-Database/#review) · [PR #101](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/pull/101) · [Development](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/feat/v2.5.0-listening-pronunciation) · [Evidence](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/archive/v2.5.0-acceptance/validation/v2.5.0-acceptance)

| Revision | SHA |
| --- | --- |
| Base | [6293ca99230b988a78aaedeadb64a2ae38ec3eba](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/6293ca99230b988a78aaedeadb64a2ae38ec3eba) |
| Reviewed PR head | [1910fd15cfa9ee0bb2574d82fd860c8f5fcf5cfc](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/1910fd15cfa9ee0bb2574d82fd860c8f5fcf5cfc) |
| GitHub test merge | fb1a3fdbfeb28b29a7788669ece0a7d97c46f530 |
| Main merge | [bae97e2732f5eec684d6ce0a7cdbf5d5e6b1e662](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/commit/bae97e2732f5eec684d6ce0a7cdbf5d5e6b1e662) |
| Shared release tree | 7260e797ed5560decf2ae50fedbd2a163e637c40 |

[PR gate](pr-gate.json) and [main gate](main-gate.json) include every run, check and job link. [Deployment](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/49017620288/job/150771709962) succeeded for the merge above. The [site manifest](live-site.json) compares 78 deployed responses with the tested build, including the shell, all exercise shards and both pitch files.

The 14 PR checks passed before merging. On the main push, the Pages workflow’s PR-only validate job was inapplicable. All six applicable checks succeeded.

## Results

- 215 web tests and 568 Python tests passed locally with pinned source packages. See [local checks](local/acceptance.json) and [CI receipts](acceptance.json).
- [Twenty-five exercises](evidence/dictation-evidence.json) passed online, with individual N5–N1 downloads and with the complete offline dictionary. Recordings are simulated or synthetic. No physical microphone, hardware playback or audible pronunciation quality was evaluated.
- [Permissions](evidence/permissions.json) document text attribution, unchanged UniDic evidence and the decision to omit all human clips. Text credits apply to screenshots. The source links and identifiers are in the exercise audit. Kana prompts are project annotations.
- The course catalog matches the [previous acceptance](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/tree/0a3c34f35c951a5f531c636a5eaecc5d1a030338/validation/v2.4.0-acceptance) for 7,777 identities and 780 lessons. All 10,924 written patterns remain. Nineteen search fixtures and four example ranking comparisons match that baseline.
- The [public upgrade](continuity/public-after.json) preserves a synthetic V2.4.0 browser's review history, score, lesson checkpoint, goal, backup and saved N5 pack. The [interruption test](continuity/public-recovery.json) keeps N5 available during an interrupted N4 replacement and verifies the resumed download. The mixed-shell interruption is reproduced locally.
- Browser plugin not available. The browser test uses Playwright with fresh Chromium profiles at desktop and mobile sizes (1240×900, 1280×880 and 375×812). The public page identity, application rendering, error overlay check, console health, layout and interactions passed. Screenshots in local and live show synthetic examples only. The local static server's expected missing loopback API probe is tracked separately. No real learner data is included.

Use [the release instructions](https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/blob/bae97e2732f5eec684d6ce0a7cdbf5d5e6b1e662/docs/v2.5.0.md) for the source and browser checks. The [SHA-256 inventory](SHA256SUMS) covers every evidence file except itself. Run `shasum -a 256 -c SHA256SUMS` from this directory.
