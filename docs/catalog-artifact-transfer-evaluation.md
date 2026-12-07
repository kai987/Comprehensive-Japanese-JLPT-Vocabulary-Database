# Catalog artifact transport evaluation

Run: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47878956598

Frozen public catalog: 351,643,141 bytes in 1,351 data files (excluding integrity inventory); all ten transfers preserved the exact sealed inventory and every file hash. Two repetitions per configuration in reversed order on one runner, real Actions upload/download, no source rebuild or Pages deployment.

| Mode | Transport median (s) | Artifact bytes | Including metadata (s) |
|---|---:|---:|---:|
| zip0 | 7.367 | 352045092 | 8.886 |
| zip1 | 7.389 | 86618717 | 7.739 |
| zip3 | 8.285 | 81792857 | 8.717 |
| zip6 | 11.736 | 72692090 | 13.234 |
| zstd3 | 4.241 | 71242220 | 5.752 |

Use Tar + Zstandard level 3 with two threads and uncompressed outer Actions ZIP for the internal catalog handoff. Measured median transport reduction 48.81%; including metadata 34.01%. Production adoption requires secure restore, compressed SHA-256 verification, identical public files, backward-compatible cross-project recovery, and independent two-runner integration (PR #34). No change to official GitHub Pages artifact or catalog content. Local archive benchmark timings do not predict full CI wall time; workflow scheduling/network vary.

The initial experiment workflow was rejected before execution; runner paths were moved into a step, and the corrected experiment passed. Complete trials are preserved in validation/catalog-artifact-transfer-2026-12-07.json.
