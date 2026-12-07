# V1.8.0 public vocabulary client

The data project owns the public JSON contract and the MIT-licensed, dependency-free ESM client at web/public/sdk/v1/client.mjs (TypeScript declaration alongside it). Consumer projects vendor **the same source bytes from an explicit commit**, not execute changing remote JavaScript. The deployed catalog is the data source, not a public Python server.

```js
import {createVocabularyClient} from './vendor/client.mjs'
const client=createVocabularyClient()
const snapshot=await client.openSnapshot()
const result=await snapshot.lookup({word:'間柄',reading:'あいだがら'})
if(result.status==='matched') {
  const entry=await snapshot.getEntry(result.candidates[0].id)
}
```

A snapshot pins manifest and inventory together by SHA-256; each loaded shard is verified against that inventory before parsing. Versioned URLs, bounded cache, shared in-flight fetches, bounded concurrency (4) and timeout (12 s). Lookup is exact normalized written form and optional reading; no prefix guesses or silent ambiguous selection. A listed shard returning 404 is unavailable, not no match; an unlisted shard may be absent. Batch up to 200 inputs and explicit prefix search up to 100 results. Errors have stable codes. Use a fresh snapshot for a retry or after data publication; old versions may no longer be hosted.

makeReference validates an actual entry/form/reading pair and includes ent_seq, normalized key, dictionary SHA, public version and semantic fingerprint. This establishes lexical identity, NOT the intended contextual sense. Consumer records and IDs remain authoritative; no writes to learning history. Third-party JLPT labels remain estimates. No private research scores, exam evidence, corpus tables or user data are fetched. HTTPS only (loopback HTTP for development), credentials omitted, no-referrer, static data requests only. Preserve manifest attribution and original project explanations; do not present unreviewed Chinese glosses as verified translations. dictionaryLink constructs a proposed consumer link contract; the receiving deep-link and shared review UI are implemented in later stages.

Run npm test in web; the synthetic fixture verifies ambiguity, exact vs prefix, batching, snapshot integrity, missing shard distinctions and identity. No external source requests are required for CI. Local full SQLite/Python services remain separate.
