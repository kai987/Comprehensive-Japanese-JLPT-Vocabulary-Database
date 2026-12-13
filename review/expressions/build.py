"""Build the bilingual review page from the pinned public catalog and project drafts."""

from collections import Counter
from pathlib import Path
import argparse
import json
import re

from scripts import example_coverage as coverage, japanese_layer as ja, pos_index

HERE = Path(__file__).resolve().parent
OUTPUT = HERE.parents[1] / "data" / "private" / "expression-examples"
BATCH = HERE / "drafts.jsonl"
LOCK = HERE / "catalog-lock.json"
FORMAT = "jlpt-expression-review-v1"
require = ja.require


def japanese_hash(row):
    """Bind the translation to the exact pre-translation record, including its pair."""
    return ja.digest({k: v for k, v in row.items() if k not in ("zh", "jaHash")})


def read_drafts(path):
    drafts = {}
    sentences = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        require(
            isinstance(row, dict)
            and set(row)
            == {
                "id",
                "sense",
                "targetHash",
                "pair",
                "ja",
                "zh",
                "jaHash",
                "method",
                "reviewStatus",
            },
            "invalid expression draft fields",
        )
        key = row["id"], row["sense"]
        require(
            all(ja.positive(i) for i in key) and key not in drafts,
            f"duplicate or invalid key {key}",
        )
        require(
            row["method"] == "ai_assisted" and row["reviewStatus"] == "unreviewed",
            f"unauthorized status {key}",
        )
        require(ja.fingerprint(row["targetHash"]), f"missing source fingerprint {key}")
        pair = row["pair"]
        require(
            isinstance(pair, dict)
            and set(pair) == {"form", "reading"}
            and all(ja.nonempty(x) for x in pair.values()),
            f"invalid pair {key}",
        )
        text = row["ja"]
        require(
            ja.nonempty(text)
            and text == text.strip()
            and len(text) <= 1000
            and not re.search(r"[\x00-\x1f<>|~@^{}]", text)
            and re.search(r"[ぁ-ヿ一-鿿]", text)
            and text[-1] in "。！？…」』!?"
            and text.rstrip("。！？…」』!?") != pair["form"],
            f"malformed sentence {key}",
        )
        require(text not in sentences, f"duplicate draft sentence {key}")
        sentences.add(text)
        zh = row["zh"]
        require(
            ja.nonempty(zh)
            and zh == zh.strip()
            and len(zh) <= 1000
            and zh != text
            and re.search(r"[一-鿿]", zh)
            and not re.search(r"[\x00-\x1f<>|~@^{}]", zh)
            and zh[-1] in "。！？…”」』!?",
            f"malformed Chinese translation {key}",
        )
        require(row["jaHash"] == japanese_hash(row), f"stale translation for {key}")
        drafts[key] = row
    return drafts


def risks(sense, pair, text):
    notes = set(sense.get("notes", []))
    tags = []
    if sense.get("restrictions"):
        tags.append("restricted")
    if notes.intersection({"&arch;", "&obs;", "&rare;", "&dated;", "&obsc;", "&hist;"}):
        tags.append("historical")
    if notes.intersection(
        {"&derog;", "&vulg;", "&sens;", "&sl;", "&on-mim;", "&ksb;", "&osb;"}
    ):
        tags.append("register")
    if pair and pair["form"] not in text:
        tags.append("surface")
    return tags


def material(entry, sense, definitions, notes, draft):
    """Preserve every source example at its own sense, never borrow from a sibling."""
    sid = sense["id"]
    key = entry["id"], sid
    target = ja.source_hash(entry, sense)
    pairs = ja.sense_pairs(entry, sense)
    examples = []
    for ex in entry.get("examples", []):
        if ex["sense"] != sid or not ex["ja"].strip():
            continue
        require(
            ex["source_type"] == "tat" and str(ex["source_id"]).isdigit(),
            f"unknown source {key}",
        )
        examples.append(
            dict(
                origin="core",
                ja=ex["ja"],
                en=ex.get("en", ""),
                source=str(ex["source_id"]),
                target=ex.get("target", ""),
            )
        )
    for definition in definitions:
        if (
            definition.get("status") not in ("supplement", "reviewed")
            or definition.get("sense") != sid
        ):
            continue
        if not any(t.strip() for t in definition["examples"]):
            continue
        require(
            definition["targetHash"] == target
            and definition["pairs"]
            and all((p["form"], p["reading"]) in pairs for p in definition["pairs"]),
            f"unbound supplement {key}",
        )
        note = next((n for n in notes if n["definitionKey"] == definition["key"]), None)
        if note:
            require(
                note["definitionHash"] == definition["sourceHash"]
                and note["targetHash"] == target
                and note["sense"] == sid
                and note["pairs"]
                and set(ja.pairs(note["pairs"])) <= set(ja.pairs(definition["pairs"]))
                and [t["ja"] for t in note["exampleTranslations"]]
                == definition["examples"],
                f"unbound translation {key}",
            )
        for j, sentence in enumerate(definition["examples"]):
            if sentence.strip():
                examples.append(
                    dict(
                        origin="project",
                        ja=sentence,
                        source=definition["key"],
                        zh=note["exampleTranslations"][j]["zh"] if note else "",
                        method=definition["method"],
                        reviewStatus=definition["reviewStatus"],
                        sourceHash=definition["sourceHash"],
                        pairs=note["pairs"] if note else definition["pairs"],
                    )
                )
    if draft:
        require(not examples, f"existing examples would overlap draft {key}")
        require(
            (draft["id"], draft["sense"]) == key and draft["targetHash"] == target,
            f"stale sense {key}",
        )
        pair = draft["pair"]
        require((pair["form"], pair["reading"]) in pairs, f"pair outside sense {key}")
        examples.append(
            dict(
                origin="draft",
                ja=draft["ja"],
                zh=draft["zh"],
                pairs=[pair],
                source=ja.digest(draft),
                method=draft["method"],
                reviewStatus=draft["reviewStatus"],
            )
        )
    require(examples, f"no example for {key}")
    return target, examples


def assemble(rows, browse, drafts, identity, extra_flags):
    index = {row[0]: row[1:] for row in browse}
    require(len(index) == len(browse), "duplicate entry in expression index")
    data, consumed, seen = {}, set(), set()
    hidden = 0
    for entry, definitions, notes, supplements, references in rows:
        eid = entry["id"]
        require(
            ("expression" in pos_index.entry_groups(entry)) == (eid in index),
            f"POS index mismatch for {eid}",
        )
        if eid not in index:
            continue
        require(eid not in seen, f"repeated entry {eid}")
        seen.add(eid)
        form, reading, level = index[eid]
        visible = coverage.sense_state(
            entry, definitions, notes, supplements, references
        )["readable"]
        hidden += len(entry["senses"]) - len(visible)
        for sense in entry["senses"]:
            sid = sense["id"]
            if sid not in visible:
                continue
            key = eid, sid
            draft = drafts.get(key)
            target, examples = material(entry, sense, definitions, notes, draft)
            require(key not in data, f"repeated sense {key}")
            flags = risks(sense, draft["pair"] if draft else None, examples[0]["ja"])
            if len(visible) > 1:
                flags.append("multiple")
            if key in extra_flags:
                flags.append("check")
            if draft:
                consumed.add(key)
            pos = ja.effective_pos(entry, sense)
            entry_record = dict(
                id=eid,
                sense=sid,
                form=form,
                reading=reading,
                level=level,
                pos=pos,
                isExpression="expression" in pos_index.groups_for(pos),
                targetHash=target,
                restrictions=sense.get("restrictions", []),
                notes=sense.get("notes", []),
                examples=examples,
                flags=flags,
                en=[g["text"] for g in sense["glosses"] if g["lang"] == "eng"],
                zh=[
                    g["text"]
                    for t in entry.get("translations", [])
                    if t["master_sense"] == sid
                    for g in t["glosses"]
                ],
            )
            if key in extra_flags:
                entry_record["check"] = extra_flags[key]
            if draft:
                # Only the initial Japanese-only file has this exact projection.
                original = dict(examples[0], source=draft["jaHash"])
                del original["zh"]
                entry_record["japaneseFingerprint"] = ja.digest(
                    dict(entry_record, examples=[original])
                )
            entry_record["fingerprint"] = ja.digest(entry_record)
            data[key] = entry_record
    require(seen == set(index), "missing entry shards")
    require(consumed == drafts.keys(), "hidden, orphan or out-of-scope draft")
    require(
        extra_flags.keys() <= consumed
        and all(ja.nonempty(t) for t in extra_flags.values()),
        "invalid caution or unknown draft",
    )
    rank = {eid: i for i, eid in enumerate(index)}
    items = [data[key] for key in sorted(data, key=lambda k: (rank[k[0]], k[1]))]
    require(
        {r["id"] for r in items} == seen, "expression entry without readable senses"
    )
    retained_texts = {
        e["ja"] for r in items for e in r["examples"] if e["origin"] != "draft"
    }
    require(
        not any(d["ja"] in retained_texts for d in drafts.values()),
        "draft duplicates existing example",
    )
    counts = {}
    for group in ["all", "N5", "N4", "N3", "N2", "N1", "ungraded"]:
        part = [
            r for r in items if group == "all" or (r["level"] or "ungraded") == group
        ]
        sources = Counter(r["examples"][0]["origin"] for r in part)
        counts[group] = dict(
            entries=len({r["id"] for r in part}),
            senses=len(part),
            expressionSenses=sum(r["isExpression"] for r in part),
            core=sources["core"],
            project=sources["project"],
            drafts=sources["draft"],
            translatedDrafts=sum(
                ex["origin"] == "draft" and bool(ex["zh"])
                for r in part
                for ex in r["examples"]
            ),
            sentences=sum(len(r["examples"]) for r in part),
        )
    info = dict(
        format=FORMAT,
        catalog=identity,
        counts=counts,
        hiddenSensesExcluded=hidden,
        priorityChecks=len(extra_flags),
        surfaceChecks=sum("surface" in r["flags"] for r in items),
        publishedChanges=0,
        draftApprovals=0,
        contentHash=ja.digest([r["fingerprint"] for r in items]),
        japaneseContentHash=ja.digest(
            [r.get("japaneseFingerprint", r["fingerprint"]) for r in items]
        ),
    )
    return dict(info=info, items=items)


def render(workspace):
    raw = json.dumps(
        workspace, ensure_ascii=False, separators=(",", ":"), allow_nan=False
    )
    template = (HERE / "review.template.html").read_text(encoding="utf-8")
    require(template.count("@@DATA@@") == 1, "invalid review template")
    html = template.replace("@@DATA@@", raw.replace("<", r"\u003c"))
    return html, raw


def public_page(workspace, path, expected):
    """Only the standalone, empty-feedback page is a public artifact."""
    require(
        workspace["info"] == expected, "review content differs from release summary"
    )
    html, _ = render(workspace)
    with path.open("x", encoding="utf-8") as f:
        f.write(html)


def output(workspace, destination):
    destination.mkdir(mode=0o700, parents=True, exist_ok=True)
    html, raw = render(workspace)
    for name, text in [
        ("review.html", html),
        ("senses.json", raw + "\n"),
        (
            "summary.json",
            json.dumps(workspace["info"], ensure_ascii=False, indent=2) + "\n",
        ),
    ]:
        dest = destination / name
        tmp = dest.with_suffix(dest.suffix + ".new")
        with tmp.open("x", encoding="utf-8") as f:
            tmp.chmod(0o600)
            f.write(text)
        tmp.replace(dest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--page", type=Path, help="write only a new standalone review HTML file"
    )
    mode.add_argument(
        "--check",
        action="store_true",
        help="verify only, without writing the private workspace",
    )
    args = parser.parse_args()
    rows, identity = coverage.catalog_rows(args.catalog, frozen_lock=LOCK)
    catalog = (
        args.catalog
        if (args.catalog / "manifest.json").exists()
        else args.catalog.parent
    )
    browse = coverage.read_json(
        catalog / identity["version"] / "pos" / "expression.json"
    )
    flags = coverage.read_json(HERE / "cautions.json")
    cautions = {(r["id"], r["sense"]): r["reason"] for r in flags}
    require(len(cautions) == len(flags), "duplicate caution")
    workspace = assemble(rows, browse, read_drafts(BATCH), identity, cautions)
    if args.page:
        public_page(workspace, args.page, coverage.read_json(HERE / "summary.json"))
    elif not args.check:
        output(workspace, OUTPUT)
    print(json.dumps(workspace["info"], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
