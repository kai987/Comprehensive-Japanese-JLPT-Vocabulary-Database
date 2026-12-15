"""Rebuild the optional, separately licensed WLSP preview. No network or learner data."""
import argparse
import csv
import hashlib
import json
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOCK = json.loads(Path(__file__).with_name("sources.json").read_bytes())
OUT = ROOT / "web/src/wlsp"


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def source(directory, name):
    ref = LOCK[name]
    path = directory / name / ref["file"]
    require(digest(path.read_bytes()) == ref["sha256"], "Changed input: " + name)
    return path


def key(form, reading):
    reading = unicodedata.normalize("NFC", reading)
    return (unicodedata.normalize("NFC", form),
            "".join(chr(ord(c)-96) if "ァ" <= c <= "ヶ" or c in "ヽヾ" else c for c in reading))


def applies(sense, pair):
    limits = defaultdict(set)
    for row in sense["restrictions"]:
        require(row["type"] in ("stagk", "stagr"), "Unknown restriction")
        limits[row["type"]].add(row["value"])
    return all(not limits[t] or val in limits[t] for t, val in zip(("stagk", "stagr"), pair))


def compatible(kind, tags):
    for tag in tags:
        if kind == "体" and (tag == "n" or tag.startswith("n-") or tag in {"pn", "num", "ctr"}):
            return True
        if kind == "用" and tag.startswith("v") and tag not in {"vs", "vt", "vi"}:
            return True
        if kind == "相" and tag.startswith(("adj-", "adv")):
            return True
        if kind == "他" and tag in {"int", "conj", "prt"}:
            return True
    return False


def wlsp(directory):
    words, locations = {}, {}
    pairs = defaultdict(set)
    with source(directory, "WLSP").open(encoding="cp932", newline="") as f:
        for row in csv.reader(f):
            require(len(row) == 15, "Unexpected WLSP schema")
            rid = int(row[0])
            loc = "-".join(row[7:11])
            require(rid not in words and loc not in locations, "Duplicate record")
            words[rid] = row
            locations[loc] = rid
            form, reading = row[12:14]
            if form != "＊" and not (row[2] == "B" and any(c in form+reading for c in "・／")):
                pairs[key(form, reading)].add(rid)
    lemmas = defaultdict(set)
    missing = 0
    with source(directory, "WLSP2UniDic").open(encoding="utf8") as f:
        next(f)
        for line in f:
            info, lemma = line.rstrip("\r\n").split("\t")
            code, label, loc = info.split(",")
            if loc not in locations:
                missing += 1
                continue
            rid = locations[loc]
            row = words[rid]
            require(row[7] == code and label == "-".join(x or "*" for x in row[3:7]), "Location drift")
            lemmas[rid].add(lemma)
    require(missing == 2 and len(words) == 101067, "Changed WLSP coverage")
    return words, pairs, lemmas


def reference(directory, words, pairs):
    """Build the standalone WLSP view with no course IDs or dictionary text."""
    topics = {}
    included = {rid for ids in pairs.values() for rid in ids}
    for rid in sorted(included):
        row = words[rid]
        topic = topics.setdefault(row[7], {"area": row[5], "label": row[6], "words": [], "contrasts": []})
        require((topic["area"], topic["label"]) == (row[5], row[6]), "Inconsistent topic")
        topic["words"].append([rid, row[12], row[13]])
    # Preserve the source headwords here, even for compound endpoints.
    # Never use these survey records as dictionary or assessment links.
    with source(directory, "WLSP-antonym").open(encoding="cp932") as f:
        next(f)
        for line in f:
            row = line.rstrip("\r\n").split("\t")
            if row[25] in ("", "-"):
                continue
            a, b = map(int, row[1:3])
            require(all(words[r][7] == row[4] and words[r][11] == row[i+5]
                        for i, r in enumerate((a, b))), "Unverified survey endpoint")
            topics[row[4]]["contrasts"].append([row[5], row[6], row[25]])
    require(len(topics) == 895 and len(included) == 98757 and
            sum(len(t["contrasts"]) for t in topics.values()) == 5538, "Reference coverage drift")
    return topics


def contrasts(directory, words, eligible):
    seen, edges = set(), []
    with source(directory, "WLSP-antonym").open(encoding="cp932") as f:
        next(f)
        for line in f:
            # Only the first 26 columns are stable across the two row layouts.
            row = line.rstrip("\r\n").split("\t")
            require(len(row) in (43, 45) and row[11] == row[16] == "20", "Unexpected survey schema")
            if row[25] in ("", "-") or max(float(row[8]), float(row[13])) > 0.5:
                continue
            a, b = map(int, row[1:3])
            if not {a, b} <= eligible:
                continue
            require(all(words[r][7] == row[4] and words[r][11] == row[i+5]
                        for i, r in enumerate((a, b))), "Invalid endpoint")
            require(a != b and tuple(sorted((a, b))) not in seen, "Invalid contrast")
            seen.add(tuple(sorted((a, b))))
            edges.append([a, b, row[25]])
    return sorted(edges)


def build(catalog, directory):
    sys.path.insert(0, str(ROOT))
    from scripts.example_coverage import catalog_rows, sense_state

    require(digest((catalog/"catalog-integrity.json").read_bytes()) == LOCK["inventory"], "Unexpected inventory")
    rows, meta = catalog_rows(catalog.resolve())
    require(meta["snapshot"] == LOCK["snapshot"], "Unexpected snapshot")
    root = catalog / meta["version"]
    courses = json.loads((ROOT/"web/src/progress-courses.json").read_bytes())
    course = {i: (c["level"], form, reading) for c in courses for i, form, reading in c["rows"]}
    require(len(course) == 7777 and all(c["snapshot"] == meta["snapshot"] for c in courses), "Course drift")
    pitch = {r["id"]: r["patterns"] for r in json.loads((root/"pitch-accent.json").read_bytes())}
    entries, owners, meanings = {}, {}, {}
    for entry, *layers in rows:
        i = entry["id"]
        pairs = [(p["form"], p["reading"]) for p in entry["pairs"]]
        for pair in pairs:
            k = key(*pair)
            if owners.setdefault(k, i) != i:
                owners[k] = None
        if i in course:
            visible = sense_state(entry, *layers, language="ja")["readable"]
            entries[i] = pairs, [s for s in entry["senses"] if s["id"] in visible]
            for sense in entries[i][1]:
                sid = sense["id"]
                glosses = [g["text"] for g in sense["glosses"] if g["lang"] in ("eng", "zho")]
                glosses += [g["text"] for tr in entry.get("translations", []) if tr["master_sense"] == sid
                            for g in tr["glosses"]]
                meanings[f"{i}/{sid}"] = list(dict.fromkeys(g.strip() for g in glosses if g.strip()))
    require(entries.keys() == course.keys(), "Missing course word")

    # Dictionary side, generated without consulting WLSP. Keep only unique senses.
    lookup = {}
    for i, (pairs, senses) in entries.items():
        for pair in pairs:
            k = key(*pair)
            matching = [s["id"] for s in senses if applies(s, pair)]
            if owners[k] == i and len(matching) == 1:
                lookup.setdefault(k, set()).add((i, matching[0], course[i][0], *pair))

    # A single sense may permit both kana scripts (e.g. 友達). Prefer the
    # exact lesson spelling only when the owner AND sense are identical.
    for options in lookup.values():
        if len(options) > 1 and len({r[:2] for r in options}) == 1:
            preferred = {r for r in options if r[2:] == course[r[0]]}
            if preferred:
                options.intersection_update(preferred)

    words, by_pair, lemmas = wlsp(directory)
    eligible, primary = {}, set()
    for i, (pairs, senses) in entries.items():
        _, form, reading = course[i]
        main = (form, reading)
        if main not in pairs:
            alternatives = [p for p in pairs if p[0] == form and key(*p) == key(*main)]
            require(len(alternatives) == 1, "Ambiguous lesson pair")
            main = alternatives[0]
        for sense in senses:
            hits = set()
            for pair in pairs:
                if applies(sense, pair):
                    hits.update(by_pair.get(key(*pair), ()))
            if len(hits) != 1:
                continue
            rid, = hits
            row = words[rid]
            k = key(*row[12:14])
            choices = lookup.get(k, set())
            if (len(choices) != 1 or row[2] == "B" or "［" in row[11]
                    or not compatible(row[3], sense["pos"])):
                continue
            choice, = choices
            if choice[:2] != (i, sense["id"]):
                continue
            eligible[rid] = choice
            if choice[3:] == main and any(
                (pat["form"], pat["reading"]) == main and sense["id"] in pat["senseIds"]
                and str(pat["lemmaId"]) in lemmas[rid] for pat in pitch.get(i, [])
            ):
                primary.add(rid)

    edges = contrasts(directory, words, eligible.keys())
    selected = primary | {rid for a, b, _ in edges for rid in (a, b)}
    require(len(primary) == 2087 and len(edges) == 51 and len(selected) == 2097, f"Candidate drift: {len(primary)}, {len(edges)}, {len(selected)}")
    require(len({eligible[r][0] for r in selected}) == len(selected), "Multiple matches per entry")
    # Only WLSP-native columns and relationships. No dictionary IDs, translations or levels.
    records = []
    for rid in sorted(selected):
        r = words[rid]
        records.append([rid, r[12], r[13], "-".join(r[7:11]), r[6], sorted(lemmas[rid]) if rid in primary else []])
    output = {
        "dictionary": {"license": "CC BY-SA 4.0", "snapshot": meta["snapshot"],
                       "licenseUrl": "https://creativecommons.org/licenses/by-sa/4.0/",
                       "source": "JMdict © EDRDG · https://www.edrdg.org/edrdg/licence.html",
                       "changes": "Project level, eligible spelling, reading and sense index",
                       "rows": sorted(next(iter(s)) for s in lookup.values() if len(s) == 1)},
        "wlsp": {
            "license": "CC BY-NC-SA 3.0",
            "licenseUrl": "https://creativecommons.org/licenses/by-nc-sa/3.0/",
            "source": "https://www2.ninjal.ac.jp/bunruigoihyo/",
            "changes": "Selected and reformatted records, lemma links and contrast types for noncommercial study",
            "credits": [
                "国立国語研究所 (2004)『分類語彙表増補改訂版データベース』ver.1.0 (2018 ver.1.0.1)",
                "国立国語研究所 (2020)『分類語彙表番号-UniDic語彙素番号対応表』ver.1.0.2",
                "近藤明日子・田中牧郎 (2020)「分類語彙表番号-UniDic語彙素番号対応表」の構築『国立国語研究所論集』18, 77–91.",
                "National Institute for Japanese Language and Linguistics (2019) WLSP-antonym ver.1.0",
                "加藤祥ほか (2021)『分類語彙表』に対する反対語情報付与 https://doi.org/10.5715/jnlp.28.60",
            ],
            "records": records,
            "contrasts": edges,
        },
    }
    output["reference"] = {**{k: v for k, v in output["wlsp"].items() if k not in ("records", "contrasts")},
                           "topics": reference(directory, words, by_pair)}
    # The search vocabulary is an independent dictionary index, never a WLSP crosswalk.
    output["meanings"] = {
        "snapshot": meta["snapshot"], "license": "CC BY-SA 4.0",
        "licenseUrl": output["dictionary"]["licenseUrl"],
        "source": "JMdict © EDRDG, Tomoshi (Y1Z) https://github.com/tomoshi-app/tomoshi-dict-data",
        "changes": "Selected and deduplicated sense glosses for local course search",
        "terms": {f"{i}/{sid}": meanings[f"{i}/{sid}"] for i, sid, *_ in output["dictionary"]["rows"]},
    }
    return output


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("catalog", type=Path)
    parser.add_argument("sources", type=Path)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = build(args.catalog, args.sources)
    checks = {"inventory": LOCK["inventory"], "snapshot": LOCK["snapshot"]}
    files = {}
    for name, data in output.items():
        raw = (json.dumps(data, ensure_ascii=False, separators=(",", ":"))+"\n").encode()
        checks[name] = digest(raw)
        files[name+".json"] = raw
    files["checks.json"] = (json.dumps(checks, indent=2)+"\n").encode()
    for name, raw in files.items():
        if args.check:
            require((OUT/name).read_bytes() == raw, "Stale preview: "+name)
        else:
            (OUT/name).write_bytes(raw)
        print(name, len(raw), digest(raw))


if __name__ == "__main__":
    main()
