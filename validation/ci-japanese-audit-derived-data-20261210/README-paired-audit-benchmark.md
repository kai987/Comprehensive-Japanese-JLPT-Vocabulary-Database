# Japanese audit paired experiment

This archived driver is read-only with respect to both checkouts, the sealed
catalog and pinned source archives. It does not build a new catalog. The original
source bytes are preserved; the archived comparison retains its original paths.
Those paths describe the experiment environment and are not required installation
locations.

## Run

Wait until implementation edits and concurrent test/build work are finished.
Each sample starts a fresh Python process and hashes the implementation before
running. An edit to a tracked production/audit input during the experiment makes
the experiment fail. Output directories must not already exist.

```bash
git worktree add --detach ../audit-baseline a10613293ff194ea65713215ac09405e27c5f28e
git worktree add --detach ../audit-measured c5743acbe8859b3bbb9ca5029f6b19880aa1c52b
python validation/ci-japanese-audit-derived-data-20261210/paired_audit_benchmark.py \
  --baseline ../audit-baseline \
  --candidate ../audit-measured \
  --catalog /absolute/path/to/verified-catalog \
  --sources /absolute/path/to/pinned-japanese-sources \
  --modes japanese optional \
  --pairs 3 \
  --output /absolute/path/to/a/new-experiment-directory
```

To examine single-audit evidence before deciding about optional-group trials,
run `--modes japanese` first and then `--modes optional` with a distinct output
directory. This changes no other comparison behavior. The default two modes
produce twelve audit subprocesses; based on prior hosted timings, budget roughly
ten to twelve minutes, but actual local runtime may differ.

## Design and claim limits

- Three pairs per mode in order B/C, C/B, B/C; each sample gets a fresh interpreter
  and deterministic hash seed. More pairs continue the alternating order.
- `japanese` measures the single independent Japanese audit. `optional` measures
  the existing three independent audits with the real two-worker process pool.
- Candidate profiling is enabled, including its overhead. Baseline has no
  profiling argument. All proof values stay outside diagnostic profile data.
- The timed region is only the audit call, after imports and manifest/inventory
  parsing. A separate subprocess wall also includes process startup, imports,
  result serialization and RSS polling.
- Before and after all trials, the driver independently hashes every catalog
  file against `catalog-integrity.json` and all pinned Japanese source archives.
  The preflight warms the filesystem cache. This models repeated use of the same
  disk files and does not claim a cold-storage benchmark.
- Every sample retains its complete proof, canonical proof bytes and SHA-256,
  profile, timings, CPU usage, resource high-water marks, logs and memory sample
  count. Every complete proof must be byte-for-byte equal after independent
  canonical serialization within each mode. A proof mismatch stops the run.
- Profile v1 must have all ten non-overlapping phases and all nine counters.
  Phase sums must equal total (floating-point tolerance), and work counts must
  agree with the proof. Real-catalog coverage is 1,024 core shards and 256 Japanese
  buckets. No derived cache may perform more computations than the associated
  number of source records or core senses.
- Parent and child CPU usage are summed. Linux `ru_maxrss` is reported separately
  for self and children; children is the largest child's high-water mark, not the
  process-group total.
- Every 50 ms the controller sums RSS of all live processes in the isolated
  subprocess group. This includes workers and the process resource tracker. It
  counts shared pages once per process and gives a sampled lower bound on the
  peak. It is not PSS and does not claim an exact kernel process-group peak.
- `comparison.json` includes the pre/post input identities, checkout/module
  hashes, CPU/environment details, every raw result, medians, ranges and paired
  differences. `status: PASS` only appears after both proof and input stability
  checks complete.
- This establishes local audit behavior and cost. Full nine-scenario CI remains
  necessary, and local audit percentages must not be advertised as whole-CI
  acceleration.

## Preparation and execution boundary

Driver syntax and Ruff checks passed before execution. The completed local
experiment and its independent review are archived separately. Reproduction
should begin only after other CPU-heavy local work has finished; the historical
measurements are observations, not guaranteed timing targets.

## Archived inputs and result identity

The accepted local experiment is `paired-final/comparison.json`: 12 complete
samples against PR76's 219,427-entry catalog, version `f7f875e940c47e04ed7e`.
The source lock and complete input SHA identities are embedded in that report.
Provide actual verified catalog/source directories; no large input body is
embedded in this annex. Install the repository's pinned requirements first.

The measured candidate is `c5743ac...`, tree `076440...`. Final PR78 head
`92a6a100...`, tree `02123a73...`, contains an additional coordinator import fix
and isolated regression test. Its audit implementation has the same SHA-256,
but the original experiment is not relabeled as a measurement of that new tree.
A new experiment against any later head must retain its own code/input identities
and use a new output directory.

The initial prototype and streaming set-cache observation are rejected/interrupted
experiments. Their original progress JSON can still say `running` because the
controller was interrupted. Separate decision receipts explain this; neither
experiment is combined with the final 12 samples. The archived initial drivers
and audit snapshots are historical evidence, not production entry points.
