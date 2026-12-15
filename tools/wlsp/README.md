# Rebuilding the semantic resources

This local development workflow is independent of the public catalog producer. It reads the sealed V3.2.1 public catalog and three pinned noncommercial resources. It needs no learner records or private dictionary sources. See [scope, attribution and licenses](../../docs/v3.3.0.md).

Run at the repository root with Python 3.10+ and the project dependencies. Set `CATALOG` to the public directory containing `catalog-integrity.json`. Set `SOURCES` to a directory outside the checkout with these three repositories as immediate children. Use the commits and input SHA-256 hashes in [sources.json](sources.json).

- [WLSP](https://github.com/masayu-a/WLSP) supplies the Shift JIS CSV.
- [WLSP2UniDic](https://github.com/masayu-a/WLSP2UniDic) supplies the UTF-8 location-to-lemma table.
- [WLSP-antonym](https://github.com/masayu-a/WLSP-antonym) supplies the questionnaire data.

```sh
python3 tools/wlsp/build.py "$CATALOG" "$SOURCES" --check
cd web
npm test
npm run build
```

Omit `--check` to regenerate the five files in `web/src/wlsp/`. The generator validates the public inventory, input hashes, course snapshot, full classification locations and source labels. Two missing historical bridge locations are excluded. Any new snapshot or candidate drift needs fresh evaluation. Do not relax the published cohort checks just to pass a build.

## Independent payloads

- `dictionary.json` is generated from dictionary and course records before joining any WLSP source. Rows contain the entry ID, visible sense ID, level, spelling and reading. Only a unique dictionary owner and a unique compatible visible sense qualify. Equivalent kana variants in the same sense can use the exact lesson spelling.
- `wlsp.json` contains WLSP data only. Records contain record ID, headword, reading, full location, category and bridge lemma IDs. An empty lemma list indicates a contrast-only endpoint. Contrasts use two WLSP record IDs and the original type. The dataset excludes separators, compound headers, qualified headings, ambiguous matches and incompatible coarse parts of speech. Unclassified survey rows are ignored. Both presentation orders must have at least half of participants judging the words opposite.
- `meanings.json` contains only dictionary-side English and Chinese glosses for eligible course senses, selected before any WLSP association. Its keys use dictionary entry and sense IDs.
- `reference.json` contains all standalone WLSP categories. It excludes 240 separators and 2,070 compound header rows containing multiple written forms or readings. The remaining 518 B rows with a single spelling and reading are retained here. Typed survey contrasts use their own source headwords. These records have no dictionary binding.
- `checks.json` pins the inventory, snapshot and all four payload hashes. The app only joins by NFC spelling plus kana-normalized reading in memory. It checks the applicable pair and sense at display time and requires matching UniDic evidence for classification. The existing app-shell inventory covers both separately emitted assets.

The application does not export a combined dataset. Preserve the independent notices and licenses in each payload. See the [release notes](../../docs/v3.3.0.md) for reuse conditions.
