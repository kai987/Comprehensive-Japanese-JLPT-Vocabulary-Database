# V1.8.5 joint acceptance

The integration/sources.json lock pins public consumer releases and a dictionary snapshot. The cross-project workflow runs the registry against the real source checkouts and the verified catalog cache; it checks identical SDK and handoff blobs in all repositories. No raw dictionary or private history is added to Git. Manual dispatch and relevant PR checks only; no new schedules.

The live-smoke runner verifies actual deployed SDK bytes and manifest/version, exact lookup, in-memory cache reuse, and one actual shared vocabulary identity chosen from the historical registry. It opens both real public lesson pages in a fresh isolated Chromium context. It exercises explicit confirmation, one FSRS grade, duplicate prevention, unchanged original N1 progress, rejected semantic-fingerprint changes, reload, backup export and safe reimport. Tests write only temporary test-browser state. No learner data is read. The workflow checks both pinned consumer deployment runs succeeded before testing. The artifact contains registry.json, summary.json and live-smoke.json; the report lists actual checks and measured client timings, not theoretical or guaranteed timings.

The audit covers published structured daily vocabulary only, not free-text notebook, manga or exam materials. An unmatched reading/form is a review candidate, not evidence of dictionary absence. Shared exact lexical references do not identify contextual senses. Backups are local to the central FSRS store; existing consumer review and quiz histories stay independent. This is a single-browser, same-origin handoff, not multi-device synchronization.

On subsequent content or dictionary changes refresh the source lock, confirm deployments and rerun the acceptance workflow. Do not reinterpret a failed audit as a successful release. Release readiness requires ordinary CI, this joint audit, and all three Pages deployments to pass.

## V2.1.0 storage and deployment checks

The registry continues to use the pinned 4,125 historical occurrences and their original dictionary revision for SDK byte comparison. Separate deployed consumer pins verify the current SDK, handoff and resolver files against the current dictionary. All four consumer releases must have successful Pages runs.

The N1 check now reloads the selected vocabulary status and compares the persisted learning records before and after the dictionary handoff. A duplicate backup must keep the same card history, including after the V2.1.0 confirmation step. The live review panels rotated out the September 18 検証する example. Both historical occurrences remain in the frozen checks. The live SDK and the August 12 IT lesson still check 検証する → 検証. Both live review panels check the same する-stem rule with 派生する → 派生 on December 6.
