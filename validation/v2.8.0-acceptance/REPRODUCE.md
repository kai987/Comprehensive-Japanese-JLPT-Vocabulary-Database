# Reproducing the V2.8.0 checks

Run `shasum -a 256 -c SHA256SUMS` from this directory. The linked revisions in [acceptance.json](acceptance.json) identify the tested tree and deployed merge. Use disposable directories, browser profiles and synthetic fixtures throughout. No real user browsing profile, microphone, API account or third-party speech service is needed.

## Inputs and build

1. Check out the merge in a separate test directory. Use Node 24, Python with the dependencies in `requirements.txt`, and Playwright with the three engines listed in the reports. Set `ROOT` to the checkout and `W` to a fresh scratch directory. Set `PLAYWRIGHT_MODULE` to the absolute path of Playwright's `index.mjs`.
2. Use the sealed public catalog identified by [the lock](baseline/base-lock.json). Check its inventory digest and every manifest entry's length and SHA-256. Use the pinned source packages in the repository workflows for a source rebuild. [CI artifact digests](ci/catalog-input-proof.json) bind the transferred files to the head. GitHub run artifacts have a retention limit.
3. From `web` run `npm ci`, `npm test`, `npx --no-install tsc --noEmit --noUnusedLocals --noUnusedParameters` and `npm run build`. From the repository root run `python -m unittest discover -s tests -v` and `ruff check --select F821,F822,F823 scripts ci tests`. Supply the source directory required by the Python suite.
4. Put a clean copy of the built shell in `$W/site`. Set `CAT` to the sealed data directory and `PACKS` to a fresh output directory. Run `python ci/offline_levels.py "$CAT" "$PACKS" > "$W/candidate-levels.json"`. Serve these directories under `site/data` and `site/offline-levels`. Use the same catalog for both versions. Set `PREVIEW=http://127.0.0.1:18805/` and serve the site with a threaded static server. Copy the baseline lock into `$W/results/base-lock.json`.
5. Inspect [the repeat build](local/acceptance.json), [verified file counts](ci/exact-recheck.json), [course identities](evidence/course.json), [question fingerprints](evidence/exam-catalog.json) and [source evidence](evidence/dictation-evidence.json). Run the existing production workflow commands for the catalog, quality and reading comparisons. A later catalog may legitimately have different hashes.

## Browser checks

Use the merge's benchmark scripts. Set `URL` to the local root with its trailing slash and `OUT=$W/results`. For the deployed checks use the Pages URL in `LIVE`, `URL=$LIVE`, `OUT=$W/live` and fresh synthetic profiles. The release's public checks were run while that revision was deployed.

```sh
mkdir -p "$OUT"
for suite in example-evidence examination listening-pronunciation contextual-search offline-levels reading-accuracy learning-path progress-management adaptive-learning pitch-accent-browser multilingual-search chinese-search-browser offline-recovery
do
  node --experimental-strip-types "benchmarks/$suite.mjs" "$URL" "$OUT"
done
for engine in chromium webkit firefox
do
  node benchmarks/personal-vocabulary.mjs "$URL" "$OUT" "$engine"
  node benchmarks/notebook-scale.mjs "$URL" "$OUT" "$CAT" "$engine"
  node benchmarks/offline-library.mjs "$URL" "$OUT" "$engine"
done
for suite in examination listening-pronunciation
do
  node "benchmarks/$suite.mjs" "$URL" "$OUT" packs
done
```

Additional local checks used dictionary-navigation, study-reliability and personalized-learning. The first of these takes an output file. The two others take an output directory.

The text files in `probes/` are supplementary test scripts. Copy them to the disposable scratch directory without the final `.txt` suffix. The combined probe resolves its three JSON inputs relative to `ROOT` in this archive. The inline local paths from the original run have been removed. The deadline probe writes the final result directly to the results folder. The acceptance run staged that result separately before copying it there.

- Run `node "$W/combined.mjs" "$URL" "$OUT"` after example-evidence. This tests the complete catalog with simulated speech, private-input checks, backup comparisons and all exam sets.
- Run `node "$W/speed.mjs" "$URL" results` or use `live` as the last argument. Run `node "$W/wall.mjs"` on the preview. Allow over ten minutes. It uses a real clock, reloads after 30 seconds, disconnects, freezes the tab in Chromium and reconnects after checking expiry. Clock simulation in the exam suite is independent.
- On loopback only, start `python "$W/fault-server.py"` on port 18807 and run `node "$W/network.mjs"`. The script sets failure flags in scratch storage. Stop the temporary server after the run. Run `node "$W/transition.mjs"` against the preview for an alternate inventory with unchanged level blocks.
- The library test measures individual navigations while the process stays open. Repeat it with new profiles to check WebKit. For the additional persistent WebKit observation use Playwright's launchPersistentContext with an empty temporary path, identical viewport and touch options. No browser profile is part of this archive.

## V2.7.0 continuity

Serve the base build with its catalog at `http://127.0.0.1:18806/` through a disposable `$W/from-270` symlink. The same origin must serve both versions. Use the argument `previous` for local checks. The `public` variant requires a synthetic profile seeded at the actual old origin before a deployment. An already upgraded public site cannot recreate that historical state by itself.

1. Run `node "$W/upgrade.mjs" seed previous` and copy the closed `previous-synthetic` profile to `previous-original`. The checked-in V2.0.1 fixture supplies a lesson checkpoint, 9/10 score and review data. Run `node "$W/seedextra.mjs" previous partial` and repeat with `full` to create a partial transfer and a full catalog with an open exam.
2. Point `from-270` at a mixed shell containing the new index and assets with the previous worker. Run `node "$W/upgrade.mjs" interrupted previous`. This switches the symlink back to the new site during the recovery test. For an already seeded live profile use `verify public` after deployment. Test only a copy of a synthetic profile.
3. Copy the upgraded, closed `previous-synthetic` profile into `previous-recovery`. Run `node "$W/pack-recovery.mjs" previous`, then `node "$W/legacy.mjs" previous partial` and repeat with `full`. Run `node "$W/six.mjs" previous` from the resulting full-profile copy. It launches separate offline browser processes for the three selected dictionaries.
4. Run `node "$W/native.mjs" "$URL" "$OUT"` after the local upgrade generated `previous-after.json`. This inspects the interface with the engine's own voice availability, without requesting any microphone access or starting playback.

The earlier cache, connectivity and quota fault cases use temporary storage or controlled failure injection. These tests cannot establish long-term browser retention, physical device performance or an audible pronunciation result.

## Notebook data boundaries

The release's committed tests create disposable notes and collection names only at runtime. The 5,000-row generator uses the sealed local catalog and selects a verified dictionary pair per entry. Each trial searches ten distinct synthetic records after import and verifies that an earlier collection of 150 review cards was preserved. The timer includes browser automation from filling the search field to finding one matching rendered result. The import timer includes file selection, preview and confirmation. No CPU throttling was applied.

The six-dictionary probe calls the committed notebook-offline helper on a separate copy of its synthetic profile, and then disposes of all test packs in that copy. Do not attach to a personal browser. The wider-font check repeats the standard Chromium test with locally provided DejaVu Sans regular and bold before opening the editor. Run the screens probe with results or live to inspect the blank notebook interface. No private text is entered for those screenshots.

Run the browser tests and each probe with error reporting limited to stage, error type and aggregate statistics. Do not publish browser storage, note text, backups, URLs carrying private input or private session traces.
