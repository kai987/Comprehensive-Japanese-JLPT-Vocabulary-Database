# SQLite Rust migration go/no-go experiment

This branch is intentionally separate from the production builder. Neither the shared SDK nor Pages deployment changes. The input is the exact SHA-256-pinned JMdict NG 1.10 source from 2026-12-07 (219,427 entries), previously verified and deployed by run 47837313105. A missing source or a different digest is a hard failure.

## Workloads

- Raw-source workload: unchanged production `vocab.build` versus the same builder with a bounded 20,000-row INSERT buffer. Flush in foreign-key dependency order; no changes to XML parsing, normalization, DTD entity codes, metadata, indexes or integrity checks. Three alternating repetitions plus one separately instrumented original build.
- Writer-only workload: capture the actual normalized INSERT operations emitted by the original `vocab.insert`, then replay the identical binary stream through ordinary Python sqlite3, batched Python sqlite3, and a release-mode Rust rusqlite writer with reused prepared statements. Three rotated repetitions, on one runner.
- Both workloads use system Python and system SQLite. Compare the actual `sqlite_source_id()` in both languages and in the final cross-job gate. Each database must pass FK and integrity checks; all table rows (including raw XML, annotations, duplicate values and NULLs) are hashed in rowid order with typed encoding; schema/index hashes must match the original raw-source database.
- Measure raw-build wall time, process peak RSS, isolated stream capture cost, writer decode/insert/commit, index creation, row counts/integrity verification and cold Cargo lock/compile time. The independent validation fingerprints are excluded from measured build time.

## Interpretation and decision criteria

The Rust replay is an actual Rust SQLite writer, not a port of the entire gzip/XML/normalization pipeline. Its speedup includes binary decoding as well as language binding overhead, and cannot be applied to the full production cold build without accounting for normalization/transport. The raw and replay jobs run on different hosted runners; their absolute durations should not be subtracted as a controlled same-runner end-to-end comparison. Compare the alternatives within each job and report cross-job sums only as indicative.

Recommended production-admission threshold (chosen for this experiment, not a user-specified requirement): first validate byte/row-level equivalence and public/catalog consumer compatibility, then demonstrate at least 20% reproducible full-source build time savings versus optimized Python after including Rust integration overhead, with no meaningful memory regression. If that threshold is not met or if only the isolated writer is measured, retain the Python production path and optimize its batches/indexes instead. Rust compile costs and dependency maintenance must be considered; the warm-cache Pages path skips this builder entirely.

Run: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47839392321

## Completed replay result

The full 4,001,348-row normalized replay passed all nine builds. Median Python / batched Python / Rust elapsed time: 18.019 / 15.857 / 8.093 s. Median decode/insert/commit: 14.789 / 12.670 / 4.868 s. Rust and Python use the identical SQLite source ID. Capture: 22.37 s and 333,459,286 bytes; release build including cargo lock generation: 5.382 s. The full raw-source original-vs-batched test is a separate job. See `validation/sqlite-rust-replay-2026-12-07.json` for all observed trials and table fingerprints.

## Final result: full source and equivalence gate passed

Run 47839392321: all three jobs passed. Original production-builder median 47.995 s, bounded batched Python 38.275 s (20.25% reduction), RSS 36.29 → 43.39 MiB. The instrumented original build took 50.954 s; measured INSERT SQLite calls totaled 14.731 s (3,703,516 calls), entry processing including those calls 40.758 s, index/commit 0.527 s. All ten tables, their 4,001,348 rows, schema/index SHA-256 and SQLite source ID match between raw-source and replay outputs. This is logical/content equivalence, not a byte-for-byte database-file comparison.

Indicative hybrid sum (capture plus median Rust replay, measured on the replay runner): 30.463 s without compilation; 35.845 s with the measured cold Cargo step. The direct Python raw-source comparison is from a different runner, so 30.463 versus 38.275 is not a controlled integration speedup. Production deploy caches bypass cold builds entirely when reusable. Decision: recommend the bounded batched Python implementation for the next production optimization after regression validation; retain Rust as an experimental candidate, do not migrate production SQLite yet. A same-runner raw-source integrated comparison including transport, compilation/cache behavior, complete export and shared-consumer regression is necessary before adopting Rust. No production builder, SDK or deployment was changed in this experiment.
