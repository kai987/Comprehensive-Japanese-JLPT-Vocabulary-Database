# Japanese definitions delivery plan

This release adds Japanese explanations to the existing JMdict/Tomoshi catalog,
without changing entry IDs, pair restrictions, review-card identities or the
closed legacy entry schema.

## Delivery order

1. Pin redistributable sources and retain their complete license/attribution.
   Initial adapters: Japanese WordNet 2.1 with OMW English 2.0 as matching
   evidence, and NINJAL Basic Verb Handbook (2023-12-04).
2. Measure exact spelling/reading coverage on the frozen 579-word N1 sample.
   Publish only aggregates and the sample digest; keep private exam evidence
   outside this repository. Coverage is not sense-alignment accuracy.
3. Match actual spelling/reading pairs and compatible parts of speech. Preserve
   JMdict `stagk`/`stagr`. English overlap yields candidates requiring review;
   source sense numbers are never treated as JMdict sense numbers.
4. Publish a versioned, integrity-checked optional Japanese sidecar. Add
   Japanese/Chinese/English display controls and explicit missing/error states.
   Keep unaligned references separate from the formal sense explanations.
5. Add source-bound original Japanese supplements and a fingerprinted review
   queue. AI-assisted material remains unreviewed until a recorded human review.
   The initial supplement covers the seven English senses of 構える, which is
   absent from both initial Japanese source headword inventories.
6. Upgrade the N1 immersive-learning and IT/AI daily consumers through the
   shared SDK, preserving their existing pair and supported-sense filters.

## Compatibility contract

- Existing `manifest.sources` and raw `entries/*.json` remain unchanged.
- `japaneseIndex: 1` enables `japanese/index.json`, 256 entry buckets, and a
  complete `japanese/sources.json` attribution bundle.
- SDK Japanese loading is opt-in; legacy consumers incur no additional requests.
- Missing or invalid Japanese data cannot invalidate an otherwise valid core
  entry. Failure is visible and never treated as proof of missing coverage.
- Reference/candidate records are not confirmed sense mappings. They do not
  become learning answers in a restricted semantic context.
- New data joins the catalog's existing SHA-256 inventory and publication gate.
- All cache scenarios must retain byte-identical legacy core data. Additive
  Japanese output is validated separately before equivalence normalization.

## Release evidence

All six engineering delivery stages were completed and published on 2026-12-09
(Asia/Tokyo). This includes source pins and licenses, aggregate coverage,
conservative matching, the optional Japanese sidecar and language controls,
original supplements with an explicit review queue, and both consumer releases.

The seven original 構える supplements remain AI-assisted and unreviewed. The
human-reviewed count is zero; completing the review tooling does not mean that
candidates or supplements have received human approval.

See the [release record](japanese-definitions-release.md),
[release validation](../validation/v1.9.0-japanese.json),
[final CI evidence](../validation/v1.9.0-japanese-ci.json), and
[production verification](../validation/v1.9.0-japanese-live.json). Historical
local-build evidence, final CI artifacts and exact deployed versions are
recorded separately.

## Accepted follow-up releases

The user authorized sequential development, validation and deployment through
V1.9.3 on 2026-12-09 (Asia/Tokyo). All three versions are published and verified;
each version completed its existing release gates before the next was published.

| Version | Deliverable | Validation focus |
| --- | --- | --- |
| V1.9.1 | Readable-sense filtering, consolidated empty records, complete in-place expansion in both learning consumers, counted and collapsible Japanese source groups | Original IDs and lesson scope; example-only senses; language changes; no additional catalog requests while expanding |
| V1.9.2 | Extend the existing review queue with explicit word/N1 priorities, fingerprinted batch tracking, side-by-side review reports and a fixed evaluation set | Deterministic order; stale targets/sources require recheck; escaping; correct/incorrect/missed/ambiguous metrics with honest label provenance |
| V1.9.3 | Publish an initial bounded batch of priority N1 original explanations, examples, Chinese learning notes and usage guidance | Actual target senses and pairs; originality and clear AI-assisted/unreviewed status; independent content checks; full catalog and consumer verification |

V1.9.1 keeps the main dictionary's complete readable-sense list. The learning
consumers initially show ten readable senses and twelve records per source
group, then expose the remaining records without fetching more data. Empty
public-language records remain in the underlying catalog with their original
IDs, and senses with standalone Japanese examples remain readable.

V1.9.1 has been published and independently verified on all three sites. See
[the release evidence](../validation/v1.9.1-reading.json) for exact commits,
workflow runs, official artifact checksums and live interaction checks.

The fixed evaluation set in V1.9.2 distinguishes synthetic contract tests,
AI-assisted assessments and actual human judgments. It contains 29 synthetic
contracts and 28 public cases covering 26 entries, with zero human gold cases.
Tool completion or passing regression tests is not human-verified semantic accuracy.
The [review guide](japanese-review-batches.md) documents priority selection,
atomic decisions, immutable evidence and escaped comparison reports. The
[evaluation guide](japanese-review-evaluation.md) records denominators and known
false positives and misses, and the full-source CI evaluates the same fixture
against the complete sealed production candidate.
Private frozen sample rows and membership links remain outside the repository.

V1.9.2 was merged through PR #54, deployed from main commit
`b8b731c70715f302b3263220fde8c4c05f95e31c`, and verified against all 14 official
UI/SDK files plus live language switching. See [the release evidence](../validation/v1.9.2-review.json).

## V1.9.3 published content and verification

The initial bounded registry adds 47 original Japanese explanations and examples
to the seven retained 構える records. Its 54 learning notes cover 31 entries, with
52 complete bilingual example pairs and 108 collocations. Every note remains
AI-assisted and unreviewed; human-reviewed count is zero. No lesson is rewritten
and no dictionary sense is assigned to a lesson merely because its word was
selected. The 手数 lesson step-count mapping remains unresolved.

The optional learning file is bound to an exact Japanese project definition,
actual target sense and allowed spelling/reading pairs. SDK 1.2 uses explicit
dual opt-in; the local catalog service returns the same advertised capability.
The main dictionary and both consumers preserve successful dictionary content
when this optional layer fails. Content, usage and example boundaries are
documented in [the batch record](japanese-learning-batch-001.md), the exact data
contract in [the learning guide](japanese-learning.md), and final release status
in [the V1.9.3 validation record](../validation/v1.9.3-learning.json).

Full-source comparison, original-source and learning audits, fixed evaluation,
browser behavior, consumer CI and independent online artifact verification have
passed. The final core CI compared nine builds, with independent Japanese-source
and learning audits for all eight candidate builds. The deployed SDK verified
all 31 entries, 54 bound notes and 52 ordered translations against sealed public
HTTPS files. N1 and IT consumer releases completed their own main deployment and
live UI checks. Local builds, final feature-head CI, and actual main/public-site
evidence are recorded separately in [the release record](v1.9.3-release.md),
[CI evidence](../validation/v1.9.3-learning-ci.json), and
[production verification](../validation/v1.9.3-learning-live.json).
