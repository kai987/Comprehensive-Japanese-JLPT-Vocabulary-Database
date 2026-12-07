# SQLite batch/cache tuning decision

Run: https://github.com/kai987/Comprehensive-Japanese-JLPT-Vocabulary-Database/actions/runs/47868585718

All 14 full-source builds passed exact schema and table content equivalence. Same runner and source, each build starts a fresh database and process. Current 20,000-row batch/default page cache is fastest at 27.543 s and 43.58 MiB peak build RSS. A 5,000-row batch saves 3.49 MiB but is slower (27.791 s). Increasing the cache to 64 MiB raises peak RSS to about 141 MiB without speedup.

No candidate passed the predeclared 3% screening improvement and memory admission threshold; confirmation was not triggered. Keep current production defaults. This does not rule out different results on other hardware or larger dictionaries. See the complete observed trials and table fingerprints in validation/sqlite-cache-batch-2026-12-07.json.
