# V1.8.3 cross-project identity registry

The mapping is derived separately from the two projects' **actual public displayed daily vocabulary** (IT new/review/reading cards and N1 displayed vocabulary via its existing withItStudy adapter). Each occurrence retains project, scope, date, original ID, written form, reading, original level and a verified route to its lesson. Daily report Chinese/Japanese mirrors are counted once. Notebook/browser-private data, individual study statuses, raw questions, and restricted corpus evidence are excluded. No source project data is rewritten.

The exact normalized form+reading is looked up against one SHA-verified public catalog. Unique entry matches get the SDK reference (ent_seq, normalized pair, semantic fingerprint, snapshot and version). Ambiguous, missing, missing-reading and invalid queries remain separate. Same ent_seq with different normalized pairs remains related but separate. Grouping by reference is a lexical association, not an assertion that all contexts use the same sense. A stale reference requires re-verification.

Run with pinned local checkouts and the already validated catalog:
```sh
node integration/build-registry.mjs --it-root /path/it --n1-root /path/n1 --catalog-dir /path/data --sources integration/sources.json --output /tmp/registry
```
The on-demand/PR joint registry workflow uses pinned consumer commits, the catalog cache or an approved recent public catalog artifact, and existing validated import functions. Its registry.json and summary.json artifacts provide the occurrence-level mapping for further authoring/analysis. They are not mandatory downloads in the two consumer sites. No daily workflow/schedule is changed; update pins and rerun when a new historical audit is needed. Keep the original data license and attribution in the output. Run node --test integration/registry.test.mjs for deterministic unit validation.
