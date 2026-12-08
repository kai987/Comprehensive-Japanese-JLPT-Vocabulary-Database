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
