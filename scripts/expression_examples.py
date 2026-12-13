"""Project examples for expression entries. Never part of dictionary evidence."""

from __future__ import annotations

from collections import defaultdict
from functools import lru_cache
from pathlib import Path
import json
import hashlib
import re

try:
    from . import japanese_layer as ja, pos_index
except ImportError:
    import japanese_layer as ja
    import pos_index

require = ja.require
DATA = Path(__file__).with_name("expression-examples")
BATCH = DATA / "drafts.jsonl"
CAUTIONS = DATA / "cautions.json"
BUCKETS = 32
FILES = tuple(f"expression-examples/{i}.json" for i in range(BUCKETS))
SNAPSHOT = "18bcfffb78a3d3d00b2d54280aa9569bceb712dd251e4cf1b0214f03c392df66"
# Pin both the translated text and the warnings in the released review collection.
DRAFT_HASH = "3621159301696aa231e713d0c08766d8569a389fe04ed59e5156bd4c8dc551dd"
CAUTION_HASH = "dc9085fd3ca038e3fdf25817634a45604775345ad4bd1884eae83bf40566c642"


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


@lru_cache(maxsize=1)
def registry():
    for path, expected in [(BATCH, DRAFT_HASH), (CAUTIONS, CAUTION_HASH)]:
        require(
            hashlib.sha256(path.read_bytes()).hexdigest() == expected,
            f"expression collection changed: {path.name}",
        )
    drafts = read_drafts(BATCH)
    flags = json.loads(CAUTIONS.read_bytes())
    checks = {(r["id"], r["sense"]): r["reason"] for r in flags}
    require(
        len(checks) == len(flags) == 57
        and len(drafts) == 12019
        and checks.keys() <= drafts.keys()
        and all(ja.nonempty(v) for v in checks.values()),
        "invalid expression cautions",
    )
    index = defaultdict(list)
    for key, row in drafts.items():
        if key in checks:
            row = dict(row, caution=checks[key])
        index[row["id"]].append(row)
    return dict(index)


def matching(entry, candidates):
    """Revalidate on every catalog refresh. Never guess a replacement sense."""
    if not candidates or "expression" not in pos_index.entry_groups(entry):
        return []
    senses = {s["id"]: s for s in entry["senses"]}
    results = []
    for row in candidates:
        sense = senses.get(row["sense"])
        pair = row["pair"]
        if (
            entry["id"] == row["id"]
            and sense
            and (pair["form"], pair["reading"]) in ja.sense_pairs(entry, sense)
            and ja.source_hash(entry, sense) == row["targetHash"]
        ):
            results.append(row)
    return results


def project(root, manifest):
    """Join only the relevant verified entry buckets, independently of core caching."""
    index = registry()
    buckets = [[] for _ in FILES]
    targets = {
        r[0] for r in json.loads((root / "pos/expression.json").read_bytes())
    } & index.keys()
    for bucket in sorted({eid % 1024 for eid in targets}):
        for entry in json.loads((root / "entries" / f"{bucket}.json").read_bytes()):
            eid = entry["id"]
            if eid in targets:
                buckets[eid % BUCKETS].extend(matching(entry, index[eid]))
    count = sum(map(len, buckets))
    if manifest["snapshot"] == SNAPSHOT:
        require(count == 12019, "incomplete expression collection on pinned snapshot")
    return buckets, count


def write_layer(root, manifest):
    buckets, count = project(root, manifest)
    if not count:
        return {}
    (root / "expression-examples").mkdir()
    for path, items in zip(FILES, buckets):
        (root / path).write_bytes(ja.canonical(items))
    return dict(expressionExamples=1, expressionExampleCount=count)


def validate_capability(m):
    if not {"expressionExamples", "expressionExampleCount"} & m.keys():
        return False
    require(
        type(m.get("expressionExamples")) is int
        and m["expressionExamples"] == 1
        and ja.positive(m.get("expressionExampleCount"))
        and m["expressionExampleCount"] <= 12019,
        "invalid expression example metadata",
    )
    return True


def validate_layer(root, manifest):
    expected, count = project(root, manifest)
    require(
        manifest["expressionExampleCount"] == count,
        "incorrect expression example count",
    )
    for path, items in zip(FILES, expected):
        require(
            (root / path).read_bytes() == ja.canonical(items),
            f"invalid expression examples: {path}",
        )


def read_layer(root, manifest):
    index = defaultdict(list)
    if validate_capability(manifest):
        for path in FILES:
            for item in json.loads((root / path).read_bytes()):
                index[item["id"]].append(item)
    return index
