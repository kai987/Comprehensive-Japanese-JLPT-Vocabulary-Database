# Streaming Rust and parallel Python validation

Run: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47857168042
Production baseline: f1409d0c48a4013e551eaadfa4095711e67439ba
Source: frozen JMdict NG 2026-12-07, 219,427 entries; exact example and pinned Tomoshi source hashes verified.

All six complete builds (two per mode, rotated order on one hosted runner) passed. The master tables, example and Chinese sidecars, and all 1,351 public file hashes were equivalent. Rust receives a bounded binary stream via stdin with an explicit end marker; no intermediate rows file. All timed modes include the experimental sidecar backup overhead; independent fingerprinting, download, deployment and compilation are excluded.

| Mode | Complete median (s) | Master median (s) |
| --- | ---: | ---: |
| Optimized Python | 85.629 | 33.611 |
| Python + Rust stream | 91.169 | 36.869 |
| Python parallel sidecars | 78.424 | 33.755 |

Rust cold lock/build: 11.416 s. The streaming writer processed 4,001,348 rows, 333,459,287 transmitted bytes, 0-byte intermediate row file. It is 6.47% slower for the full build and 9.69% slower for the master stage than the current optimized Python baseline, even before compilation. The Python parallel mode reduces full build time by 8.41%.

Decision: do not migrate the production builder to Rust. Promote parallel Python only after the actual production-entry-point gate passes (PR #31). The production implementation removes the experimental backup copy and retains serial fallback, source licensing and atomic sealed publication. Peak parent RSS is not aggregate process memory; zero child RSS in the parallel experiment is not evidence that the children consumed no memory. Two repeats are preliminary performance evidence, not a guarantee across runner types. All recorded metrics and individual trials are archived in validation/sqlite-stream-parallel-2026-12-07.json.
