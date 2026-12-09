# Public vocabulary client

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

## SDK 1.1.0: optional Japanese definitions

```js
const entry=await snapshot.getEntry(id,{japanese:true})
// entry.japaneseStatus: available | missing | error | unsupported
// entry.japaneseDefinitions and entry.japaneseSources are verified copies.
```

Default `getEntry(id)`, lookup, lexical matching and `makeReference` retain their
original request behavior. Japanese display opts in after the user opens a
dictionary panel. A legacy manifest makes no additional requests. The optional
layer shares in-flight loads and bounded caches; a missing or invalid declared
shard produces `error` while preserving the core entry. It is not reported as
an absent definition.

Consumers must preserve actual pair restrictions and their contextual
`supportSenseIds`. References/candidates remain separately labelled source
material; omit them in a context constrained to selected senses. Only reviewed
alignments and explicitly labelled project supplements may be displayed under
a particular sense. Preserve source links, license information and review
attribution. `japaneseTargetHash` and the exported validators use the same
canonical Unicode ordering and complete target projection as the producer.

Consumers vendor the six SDK files from one explicit upstream commit and update
their blob hashes. This does not change lexical/handoff origin pins, learning
record IDs or the semantic fingerprint. See [Japanese definitions](japanese-definitions.md)
for source policy, sidecar schema and review operations.

## SDK 1.2.0: original Chinese learning supplements

```js
const entry=await snapshot.getEntry(id,{japanese:true,learning:true})
// entry.japaneseLearningStatus: available | missing | error | unsupported
// entry.japaneseLearningNotes: validated notes for this entry, in sense order.
// Core fields and successful Japanese definitions remain available on error.
```

Both options must be explicitly `true`. `learning:true` without
`japanese:true` rejects with `VocabularyError` code `input` before entry I/O.
`getEntry(id)`, `{japanese:true}` alone, lexical lookup, context matching and
`makeReference` never request the learning file. A manifest without the new
capability also causes zero learning requests, even when the caller opts in.

The three manifest fields are `japaneseLearning:1`,
`japaneseLearningEntryCount` and `japaneseLearningNoteCount`. They describe one
optional `<version>/japanese-learning.json` file. Its rows are a **flat array**
ordered by `(id,sense)`, unique by that pair. Several rows with the same entry ID
are valid; they are grouped into an ID-to-notes map rather than treated as
duplicate core entries. The SDK preserves its original `/sdk/v1/` URLs and
the six-file distribution; SDK 1.2 does not change the Japanese v1 sidecar
format or the core entry field whitelist.

Each learning row has exactly these fourteen fields:

| Fields | Contract |
| --- | --- |
| `id`, `sense` | Positive safe integers identifying the entry and sense. |
| `definitionKey`, `definitionHash` | The exact existing project supplement key and its `sourceHash`. |
| `targetHash` | The canonical public target-sense fingerprint, recomputed against the loaded core entry. |
| `pairs` | Nonempty, sorted, unique actual form/reading pairs; a subset of the parent definition and target sense scope. |
| `explanationZh`, `usageZh`, `distinctionZh` | Nonempty original Chinese learning text. No automatic translation or silent character truncation is performed. |
| `collocations` | At least one exact `{ja,zh}` record with nonempty strings. |
| `exampleTranslations` | Exact `{ja,zh}` records. The complete `ja` column equals the parent's `examples` array, in the same order, including whitespace; an empty parent column permits an empty list. |
| `method`, `reviewStatus` | Exactly `ai_assisted` and `unreviewed`. |
| `contentHash` | SHA-256 of canonical JSON for the complete row excluding only `contentHash`. |

The complete file is limited to 32 MiB and 5,000 notes; each nested list is
limited to 1,000 records. The parent must be a
`jmdict_ja_supplement` definition with `status:'supplement'`,
`method:'ai_assisted'` and `reviewStatus:'unreviewed'`. An English-overlap
candidate, a dictionary quotation, a human alignment or a differently scoped
supplement cannot serve as that parent. The SDK revalidates the selected parent
supplement, including its own source fingerprint and target projection.

### Independent availability and retry

| Status | Meaning |
| --- | --- |
| `available` | At least one note passed full entry, parent, example and content verification. |
| `missing` | The declared learning catalog is valid, but this entry has no notes. |
| `unsupported` | The manifest does not declare learning capability. |
| `error` | Capability, inventory, fetch, checksum, schema or contextual binding failed, or required Japanese parents are unavailable. |

A learning error returns an empty `japaneseLearningNotes` array while retaining
the core entry and any successful Japanese definitions and credits. It does
not masquerade as missing coverage. Retry `getEntry` with the same two options
after a transient failure; successful immutable Japanese loads remain cached
and failed learning loads may be retried. A changed catalog publication needs
a new snapshot, as before. Concurrent learning requests share one verified
file load, and returned objects are independent copies.

Three exports support applications that already use a verified catalog loader:

```js
hasJapaneseLearning(metadata) // false if absent; malformed declarations throw
await validateJapaneseLearningCatalog(rows,metadata) // Map<number, Note[]>
await validateJapaneseLearning(notes,entry) // entry includes its Japanese layer
```

The catalog validator checks all row structures, order, counts and content
fingerprints. The entry validator binds the selected notes to actual parents,
target senses and exact examples. Both must run when using a custom loader;
the custom loader must also verify the sidecar bytes against the same catalog
inventory. They do not authenticate an arbitrary origin. The standard
`getEntry` flow performs these steps itself.

### Presentation and attribution

Label these records **“项目原创学习补充 · AI辅助 · 未审校”** and retain the existing
`jmdict_ja_supplement` project attribution and CC BY-SA link. They are original
learning explanations and translations, not quotations from Japanese WordNet
or the basic verb handbook, and not independently reviewed Chinese definitions.

Continue filtering by the consumer's actual pair and supported sense IDs.
In Japanese mode, retain the original Japanese explanation and attach each
Chinese example translation only to its exact bound parent/example position.
Never attach a translation merely because an unrelated core example looks
similar. Chinese mode may show the learning explanation and its paired
examples alongside existing source Chinese, without repeating the Japanese
definition. Keep usage, collocations and distinctions accessible in a
collapsible section. English mode retains original English content.

These notes only enrich dictionary presentation. They do not change reference
keys, the semantic identity projection, review history, handoff origin pins,
audio data or the consumer's learning records. Tests use invented fixtures,
including multiple senses for one entry, restricted pairs, empty example
columns, changed content, changed parents, retry and legacy zero-request paths.

## SDK 1.3.0: source-backed N1/N2 pitch accents

```js
const entry = await snapshot.getEntry(id, { pitchAccent: true })
// entry.pitchAccents: exact spelling/reading and POS-bound source candidates
// entry.pitchAccentSources: UniDic version, original attribution and BSD license
// entry.pitchAccentStatus: available | missing | unsupported | out_of_scope | error
```

Pitch accents opt in independently of Japanese definitions and learning notes.
The existing six-file distribution and default lexical behavior are unchanged.
A legacy catalog or an entry outside N1/N2 makes no accent requests. Optional
accent failure preserves all successful core and Japanese data. Multiple accent
types remain in the source's order; separate homograph/POS candidates remain
separate. Filter by exact `form`/`reading` and, where constrained, `senseIds`.
These are dictionary forms, not inferred sentence or conjugated accents.

Custom verified loaders can use `hasPitchAccent`, `validatePitchSources`,
`validatePitchCatalog` and `validatePitchEntry`. All data files must first pass
the snapshot inventory checks. `pitchMorae` and `pitchLevels` expose the same
mora segmentation and schematic contour used by the UI. Retain the complete
source attribution and BSD license. See [pitch accent data](pitch-accent.md) for
source hashes, matching policy, measured entry/pair coverage and missing data.

## SDK 1.4.0: N1–N5 pitch accents and full-level learning capacity

Pitch matching now covers entries tagged with any of N1–N5. The original four capability
fields and `/sdk/v1/` contract remain unchanged. Source declarations may describe the
historical N1/N2 scope or the full five-level scope; the reader checks the actual source
scope before exposing a result. Untagged entries remain out of scope.

The optional Japanese learning layer accepts up to 10,000 notes while retaining its
32 MiB file limit, exact parent/target hashes, complete Japanese–Chinese example binding,
and AI-assisted/unreviewed status. This accommodates the N3–N5 expansion without dropping
existing notes. Default lexical reads still request neither optional layer.
