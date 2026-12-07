# JMdict Python parser/writer pipeline evaluation

Run: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47884398540

Production baseline: 860c976cc4887df6e5f0d2f429ce486ffc1384b1. Three rotated trials per mode on one runner, plus one instrumented serial build. All master table hashes, row counts, schema and SQLite engine matched. No omitted FK or integrity checks.

| Mode | Median seconds | Sampled combined RSS (MiB) | Reduction |
| --- | ---: | ---: | ---: |
| Serial | 26.991 | 46.05 | 0% |
| Thread | 38.099 | 61.01 | -41.15% |
| Process | 22.544 | 93.06 | 16.48% |

Process pipeline passes the 10% speedup and +96 MiB sampled memory threshold. Sampled RSS can count shared pages twice and miss short peaks. Adopt only after actual production integration (PR #35) passes full database/public catalog equivalence and regression gates. Thread contention worsened performance; Rust and cache tuning decisions remain unchanged.

Instrumented serial (27.048 s): parse/normalization/buffering/other 17.267 s, SQLite writes 6.550 s, integrity 2.042 s, FK check 0.682 s, index/commit 0.426 s, stats 0.055 s, source hash 0.016 s, schema 0.011 s. The parser residual is not pure XML parsing. All observed trials and fingerprints archived in validation/jmdict-python-pipeline-2026-12-07.json.
