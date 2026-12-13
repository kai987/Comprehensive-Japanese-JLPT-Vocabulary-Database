# Publishing morioki audio

Run from the repository root with the V3.0.3 sealed public catalog, Python 3.10+, FFmpeg with libmp3lame, Node 24, Wrangler and AivisSpeech Engine 1.3.1 on loopback. The source model, style, engine and catalog hashes are pinned. See [the credits, licenses and playback limitations](../../docs/v3.1.0.md).

## Rendering

Choose a private working directory outside the repository. The renderer reads the 7,777 course rows and selectable spelling/reading pairs, the 13,535 expression entries, the 25 dictation prompts and the 12,019 main-dictionary project examples. Sentence identity uses the exact Japanese text of an already bound example. A domain prefix separates sentence hashes from kana hashes. A changed input can never match a previous clip by ordinal position.

```sh
python3 tools/morioki/render.py "$CATALOG" "$WORK" --workers 3
python3 tools/morioki/pack.py "$CATALOG" "$WORK" "$OUTPUT"
```

Use a fresh output directory. To signal a pause, create an empty file named `pause` inside the working directory. Remove the marker and rerun the same renderer to resume. Only clips with matching checksums are reused. Engine synthesis can vary between runs. Preserve the actual rendered bytes for release verification. The renderer never needs private records or the microphone.

The local audit reads the site files in the checkout, so run it after copying the complete output as described below. Readings and dictations use 32 kbps MP3, sentences use 48 kbps MP3. Both are mono at 24 kHz. The packer checks the WAV receipts, frame encoding, length, SHA-256 and decoding. The audit verifies the set of keys against the entire source catalog and rehashes every segment.

## Distribution

Place `$OUTPUT/pages/` under `web/public/morioki/v1/` and copy `$OUTPUT/morioki-packs.json` into `web/src/`. Include the aggregate `audio-release.json` under `tools/morioki/`. No working directory, authentication files, models or R2 payloads belong in Git.

Each of 256 prefixes per kind selects a small index whose digest is pinned in the app. An index contains a pack digest and size, then an offset, byte length and SHA-256 for each clip. Pack paths are immutable. GitHub Pages serves the indexes and reading packs. A separate Cloudflare Worker reads only the public v1 objects from the private `jlpt-morioki-audio` bucket. Its URL is pinned in the client and the audit. Keep previously referenced R2 objects intact.

```sh
node --test tools/morioki/worker/worker.test.mjs
wrangler deploy --config tools/morioki/worker/wrangler.jsonc
python3 tools/morioki/audit.py "$CATALOG" --r2 "$OUTPUT/r2"
python3 tools/morioki/publish.py "$OUTPUT/r2" --upload
```

Use an authenticated Wrangler session for that bucket and Worker. Set `WRANGLER` to an absolute path if the CLI is outside PATH. The publisher verifies the manifest, uploads absent objects and checks full and ranged HTTPS responses. Omit `--upload` for read-only verification. The Worker allows cross-origin playback from the published origin. For preview testing only, pass a loopback build URL to the browser test. It serves that build under the real origin in an isolated test profile while fetching the real external R2 bytes.

```sh
node benchmarks/hosted-audio.mjs chromium http://127.0.0.1:8867/
```

After Pages deployment, omit the preview URL and compare the public media with the sealed catalog. The browser test uses the same Playwright installation as the existing browser benchmarks. Browser event checks do not measure speaker output or linguistic correctness.

```sh
python3 tools/morioki/audit.py "$CATALOG"
ALL_DICTATION=1 node benchmarks/hosted-audio.mjs chromium
node benchmarks/hosted-audio.mjs firefox
node benchmarks/hosted-audio.mjs webkit
```
