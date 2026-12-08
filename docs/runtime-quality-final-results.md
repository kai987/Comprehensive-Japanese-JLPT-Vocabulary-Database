# V1.8.9 全项目运行优化最终验收

- PR #38 tested head: 9b7097c8dfea2cef9700de43f5ddf2a9837e3dc2
- Merged main: 6b4dc8ff0bc77a9adcbd4e31de088e05ec3ce114
- Baseline: 81a90dfed9fcadbc422eebbb2ec3755f714e4a99
- All six PR workflows succeeded; all seven constituent jobs of run 47904112840 succeeded. Python 3.10 / 3.12: 94 tests each. Static undefined-name checks, strict TypeScript including unused names, shell syntax, Web build and cross-project integration succeeded.

## Measured results

| Workload | Baseline | Candidate | Result |
|---|---:|---:|---|
| Local API 1,200 calls / 8 threads | 21.668 s | 3.755 s | -82.67% |
| Local API median | 93.097 ms | 1.659 ms | exact outputs |
| Local API p95 | 445.432 ms | 147.378 ms | exact outputs |
| Local API peak RSS | 307.35 MiB | 235.02 MiB | sampled by process |
| FSRS schedule, 2,000 cards x 8 reviews x 12 ticks | 466.48 ms | 54.18 ms | -88.39% |
| FSRS grade previews (64 cards) | 6.25 ms | 7.44 ms | regression; exact results |
| SDK prefix prototype warm median | 38.30 ms | 30.39 ms | experimental only |
| Full cold build paired run A | 59.528 s | 61.067 s | +2.59% |
| Full cold build paired run B | 58.656 s | 58.410 s | -0.42% |

1,250 request queue submissions, 1,200 obsolete requests canceled, 125 actual operations started, peak 3 active, final active=0/queued=0. Browser rapid-filter stress 60 changes, exact final results, rejected one corrupted shard, zero page errors. Browser ordinary UI benchmark: three paired Chromium runs, all interaction outputs identical; extra catalog requests 4→6 and gzip entry JS 70,831→72,641 bytes. All 1,351 public files and SQLite logical fingerprints match, including seed/warm/partial layers. Warm local layer build 26.910 s in run A; remote cache overhead excluded. No production SDK change or consumer version migration. No claim that 40 or 30 second cold build target has been reached.

## Evidence

- Unified acceptance: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47904112840
- Independent production comparison: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47904112568
- Web CI: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47904112198
- SDK history: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47904112302
- Browser comparison: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47904112382
- Main production deployment: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47979874118

Structured CI reports preserved in validation/runtime-quality-2026-12-08.json. The original Actions artifacts remain the primary evidence. Deployment status is checked independently; this report records the completed PR acceptance and merge only.
