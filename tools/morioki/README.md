# Publishing morioki audio

Run from the repository root with the V3.0.3 sealed public catalog, Python 3.10+, FFmpeg with libmp3lame, Node 24, Wrangler and AivisSpeech Engine 1.3.1 on loopback. The source model, style, engine and catalog hashes are pinned. See [the credits, licenses and playback limitations](../../docs/v3.1.0.md).

## Rendering

Choose a private working directory outside the repository. The renderer reads every selectable spelling/reading pair in the sealed catalog and synthesizes 237,272 distinct vocabulary readings from fresh WAV output. It also checks the course, expression and alternate reading inventories. Dictation and example audio retain the [V3.1.0](../../docs/v3.1.0.md) source bindings and original bytes. Separate hash prefixes identify kana and example text.

```sh
python3 tools/morioki/render.py "$CATALOG" "$WORK" --workers 3
python3 tools/morioki/pack.py "$CATALOG" "$WORK" "$OUTPUT"
```

Use fresh work and output directories. Set `--engine-port` to select a separate loopback engine. For multiple running instances, repeat the flag with distinct ports in a single command. Each engine gets the specified number of workers and shares one queue. Do not run multiple render commands against one work directory. To signal a pause, create an empty file named `pause` inside the working directory. Remove the marker and rerun the same renderer to resume. Only clips with matching checksums are reused. Engine synthesis can vary between runs. Preserve the actual rendered bytes for release verification. The renderer never needs private records or the microphone.

The local audit reads the site files in the checkout, so run it after copying the complete output as described below. Vocabulary is 96 kbps mono MP3 at 44.1 kHz. The packer checks WAV receipts, padded and unpadded MP3 frames, duration, SHA-256 and decoding. It preserves the 25 dictation MP3s at 32 kbps and the indexes for 12,019 example MP3s at 48 kbps, both at 24 kHz. The audit compares all three key sets with the catalog and rehashes every segment.

## Distribution

In the candidate checkout, replace the old assets with the exact contents of `$OUTPUT/pages/` under `web/public/morioki/v1/` and copy `$OUTPUT/morioki-packs.json` into `web/src/`. Include the aggregate `audio-release.json` under `tools/morioki/`. No working directory, authentication files, models or R2 payloads belong in Git.

The first 11 digest bits select one of 2,048 vocabulary indexes. Sentences use eight bits and dictation uses a single index. An index contains a pack digest and size, then an offset, byte length and SHA-256 for each clip. Pack paths are immutable. GitHub Pages serves indexes and the standalone dictation pack. R2 holds vocabulary and sentence bytes. A separate Cloudflare Worker reads only the public v1 objects from the private `jlpt-morioki-audio` bucket. Its URL is pinned in the client and the audit. Keep previously referenced R2 objects intact.

```sh
node --test tools/morioki/worker/worker.test.mjs
python3 tools/morioki/audit.py "$CATALOG" --r2 "$OUTPUT/r2" --sentences "$PREVIOUS/r2"
python3 tools/morioki/publish.py "$OUTPUT/r2" --upload
```

Set `PREVIOUS` to the packaging directory containing the unchanged V3.1.0 R2 objects. Use an authenticated Wrangler session for the existing bucket. The read-only Worker needs no redeployment. The default upload covers vocabulary only. Use `--kind sentence` to check a separate directory of example packs. Set `WRANGLER` to an absolute path if the CLI is outside PATH. The publisher verifies the manifest, uploads absent objects and checks full and ranged HTTPS responses. Omit `--upload` for read-only verification. The Worker allows cross-origin playback from the published origin. For preview testing only, pass a loopback build URL to the browser test. It serves that build under the real origin in an isolated test profile while fetching the real external R2 bytes.

```sh
node benchmarks/hosted-audio.mjs chromium http://127.0.0.1:8867/
```

Keep the previous release available until every R2 object has passed full and ranged verification. After Pages deployment, omit the preview URL and compare the public media with the sealed catalog. The browser test uses the same Playwright installation as the existing browser benchmarks. Browser event checks do not measure speaker output or linguistic correctness.

```sh
python3 tools/morioki/audit.py "$CATALOG"
ALL_DICTATION=1 node benchmarks/hosted-audio.mjs chromium
node benchmarks/hosted-audio.mjs firefox
node benchmarks/hosted-audio.mjs webkit
```
