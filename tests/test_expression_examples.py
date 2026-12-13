"""The main dictionary should only publish exact, unreviewed expression pairs."""

from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch

from scripts import example_coverage, expression_examples as examples
from scripts.japanese_layer import source_hash
from tests.test_japanese_layer import entry, sense


class ExpressionExamplesTest(unittest.TestCase):
    def setUp(self):
        self.entry = entry()
        self.entry["senses"] = [
            sense(1, "first", ["exp"]),
            sense(2, "second", ["n"], [{"type": "stagr", "value": "おつ"}]),
        ]
        self.row = dict(
            id=1,
            sense=2,
            pair=dict(form="乙", reading="おつ"),
            targetHash=source_hash(self.entry, self.entry["senses"][1]),
            ja="乙の例です。",
            zh="这是乙的例子。",
            method="ai_assisted",
            reviewStatus="unreviewed",
        )

    def test_only_verified_same_sense_within_expression_entry(self):
        self.assertEqual(examples.matching(self.entry, [self.row]), [self.row])
        for changes in [
            dict(id=2),
            dict(sense=1),
            dict(targetHash="0" * 64),
            dict(pair=dict(form="甲", reading="こう")),
        ]:
            self.assertFalse(examples.matching(self.entry, [dict(self.row, **changes)]))
        self.entry["senses"][0]["pos"] = ["n"]
        self.assertFalse(examples.matching(self.entry, [self.row]))

    def test_exact_bucket_and_independent_validation(self):
        with (
            tempfile.TemporaryDirectory() as root,
            patch.object(examples, "registry", return_value={1: [self.row]}),
        ):
            root = Path(root)
            (root / "pos").mkdir()
            (root / "entries").mkdir()
            (root / "pos/expression.json").write_text('[[1,"A","a",""]]')
            (root / "entries/1.json").write_text(json.dumps([self.entry]))
            manifest = {"snapshot": "0" * 64}
            manifest.update(examples.write_layer(root, manifest))
            self.assertEqual(manifest["expressionExampleCount"], 1)
            examples.validate_layer(root, manifest)
            self.assertEqual(examples.read_layer(root, manifest)[1], [self.row])
            path = root / examples.FILES[1]
            path.write_text(json.dumps([dict(self.row, reviewStatus="reviewed")]))
            with self.assertRaisesRegex(ValueError, "invalid expression"):
                examples.validate_layer(root, manifest)
            with self.assertRaisesRegex(ValueError, "incomplete"):
                examples.project(root, dict(manifest, snapshot=examples.SNAPSHOT))

    def test_supplements_and_source_counts_are_distinct(self):
        self.entry["expressionExamples"] = [self.row]
        for lang in example_coverage.LANGUAGES:
            state = example_coverage.sense_state(self.entry, language=lang)
            self.assertEqual(state["displayed"], {2})
            self.assertEqual(state["missing"], {1})
            self.assertEqual(state["counts"]["coreExampleRecords"], 0)
            self.assertEqual(state["counts"]["expressionExamplePairs"], 1)

    def test_real_registry_and_cautions(self):
        rows = [r for items in examples.registry().values() for r in items]
        self.assertEqual(len(rows), 12019)
        self.assertEqual(sum("caution" in r for r in rows), 57)
        self.assertFalse(examples.validate_capability({}))
        for m in [
            {"expressionExamples": 1},
            {"expressionExampleCount": 12019},
            {"expressionExamples": True, "expressionExampleCount": 12},
        ]:
            with self.assertRaises(ValueError):
                examples.validate_capability(m)
