"""Synthetic checks for a private review build independent of the published data."""

import json
import tempfile
import unittest
from pathlib import Path

from review.expressions import build
from scripts.expression_examples import japanese_hash
from scripts import japanese_layer as ja
from tests.test_example_coverage import bundle, core, original
from tests.test_japanese_layer import entry, sense


class ExpressionReviewTest(unittest.TestCase):
    def setUp(self):
        self.entry = entry()
        self.entry["senses"] = [
            sense(1, "first", ["exp"]),
            sense(2, "second", ["n"], [{"type": "stagk", "value": "乙"}]),
            sense(3, "", ["exp"]),
        ]
        self.entry["examples"] = [dict(core(), source_type="tat")]
        self.browse = [[1, "甲", "こう", "N4"]]
        self.draft = dict(
            id=1,
            sense=2,
            pair=dict(form="乙", reading="おつ"),
            targetHash=ja.source_hash(self.entry, self.entry["senses"][1]),
            ja="表の乙を見てください。",
            zh="请看表中的乙。",
            method="ai_assisted",
            reviewStatus="unreviewed",
        )
        self.draft["jaHash"] = japanese_hash(self.draft)

    def review(self, **changes):
        return build.assemble(
            [bundle(self.entry)],
            self.browse,
            {(1, 2): dict(self.draft, **changes)},
            {},
            {(1, 2): "核对用法"},
        )

    def test_all_readable_senses_of_matched_entries(self):
        result = self.review()
        self.assertEqual(result["info"]["hiddenSensesExcluded"], 1)
        counts = result["info"]["counts"]["N4"]
        self.assertEqual(
            (counts["senses"], counts["expressionSenses"], counts["drafts"]), (2, 1, 1)
        )
        a, b = result["items"]
        self.assertEqual(a["examples"][0]["origin"], "core")
        self.assertEqual(b["examples"][0]["origin"], "draft")
        self.assertEqual(b["examples"][0]["zh"], "请看表中的乙。")
        self.assertEqual(counts["translatedDrafts"], 1)
        self.assertEqual(b["check"], "核对用法")
        self.assertIn("restricted", b["flags"])
        self.assertEqual(
            result["info"]["contentHash"], self.review()["info"]["contentHash"]
        )
        self.assertNotEqual(
            result["info"]["contentHash"],
            self.review(ja="ここは乙です。")["info"]["contentHash"],
        )

    def test_reject_unbound_and_existing(self):
        for changes in [
            dict(pair=dict(form="甲", reading="こう")),
            dict(targetHash="1" * 64),
            dict(sense=1),
            dict(ja=core()["ja"]),
        ]:
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.review(**changes)
        self.entry["examples"].append(dict(core(2, "乙を選ぶ。"), source_type="tat"))
        with self.assertRaisesRegex(ValueError, "overlap"):
            self.review()

    def test_ignore_unlinked_and_protect_retained_examples(self):
        d, n = original(self.entry, 1, ["甲を記録した。"])
        values = build.material(
            self.entry,
            self.entry["senses"][0],
            [d, dict(d, status="candidate")],
            [n],
            None,
        )[1]
        self.assertEqual([x["origin"] for x in values], ["core", "project"])
        self.assertEqual(values[1]["zh"], n["exampleTranslations"][0]["zh"])
        with self.assertRaisesRegex(ValueError, "unbound translation"):
            build.material(
                self.entry,
                self.entry["senses"][0],
                [d],
                [dict(n, definitionHash="0" * 64)],
                None,
            )
        with self.assertRaisesRegex(ValueError, "no example"):
            build.material(
                self.entry,
                self.entry["senses"][1],
                [dict(d, status="candidate")],
                [],
                None,
            )

    def test_reject_duplicate_keys_text_placeholders_and_approvals(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "test.jsonl"
            for change in [
                {},
                dict(id=2),
                dict(id=2, ja="甲を選ぶ。", reviewStatus="reviewed"),
                dict(id=3, ja="~を選ぶ。"),
                dict(id=4, ja="乙。"),
                dict(id=3, ja="甲を選ぶ。", reviewer="fake"),
            ]:
                lines = [self.draft, dict(self.draft, **change)]
                path.write_text("\n".join(map(json.dumps, lines)), encoding="utf-8")
                with self.subTest(change=change), self.assertRaises(ValueError):
                    build.read_drafts(path)

    def test_translation_is_required_and_bound_to_its_japanese_draft(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "test.jsonl"
            path.write_text(json.dumps(self.draft), encoding="utf-8")
            self.assertEqual(build.read_drafts(path)[1, 2], self.draft)
            for change in [
                dict(zh=""),
                dict(zh=self.draft["ja"]),
                dict(zh="占位~。"),
                dict(ja="乙はどこですか。"),
                dict(sense=1),
                dict(jaHash="0" * 64),
            ]:
                path.write_text(
                    json.dumps(dict(self.draft, **change)), encoding="utf-8"
                )
                with self.subTest(change=change), self.assertRaises(ValueError):
                    build.read_drafts(path)

    def test_translation_changes_invalidate_only_bilingual_fingerprints(self):
        first = self.review()
        revised = self.review(zh="请看表里的乙。")
        self.assertNotEqual(
            first["info"]["contentHash"], revised["info"]["contentHash"]
        )
        self.assertEqual(
            first["info"]["japaneseContentHash"], revised["info"]["japaneseContentHash"]
        )
        self.assertEqual(
            first["items"][1]["japaneseFingerprint"],
            revised["items"][1]["japaneseFingerprint"],
        )

    def test_no_orphans_or_skipped_missing_senses(self):
        for drafts in [{}, {(1, 2): self.draft, (1, 3): dict(self.draft, sense=3)}]:
            with self.assertRaises(ValueError):
                build.assemble([bundle(self.entry)], self.browse, drafts, {}, {})
        with self.assertRaisesRegex(ValueError, "POS index mismatch"):
            build.assemble([bundle(self.entry)], [], {}, {}, {})

    def test_detached_html_and_json(self):
        self.entry["examples"][0]["en"] = "</script><script>unsafe()</script>"
        workspace = self.review()
        with tempfile.TemporaryDirectory() as root:
            dest = Path(root) / "review"
            build.output(workspace, dest)
            self.assertEqual(json.loads((dest / "senses.json").read_bytes()), workspace)
            html = (dest / "review.html").read_text(encoding="utf-8")
            self.assertNotIn("<script>unsafe()", html)
            self.assertNotIn("@@DATA@@", html)
            self.assertIn("connect-src 'none'", html)

    def test_release_page_has_no_workspace_files_and_checks_summary(self):
        workspace = self.review()
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "expression-review.html"
            with self.assertRaisesRegex(ValueError, "release summary"):
                build.public_page(workspace, path, {"contentHash": "stale"})
            self.assertFalse(path.exists())
            build.public_page(workspace, path, workspace["info"])
            self.assertEqual(list(path.parent.iterdir()), [path])
            text = path.read_text(encoding="utf-8")
            self.assertIn(self.draft["zh"], text)
            self.assertIn(self.draft["ja"], text)
            self.assertIn("connect-src 'none'", text)
            with self.assertRaises(FileExistsError):
                build.public_page(workspace, path, workspace["info"])

    def test_release_batch(self):
        drafts = build.read_drafts(build.BATCH)
        summary = json.loads((build.HERE / "summary.json").read_bytes())
        checks = json.loads(build.CAUTIONS.read_bytes())
        self.assertEqual(len(drafts), 12019)
        self.assertEqual(len(drafts), summary["counts"]["all"]["translatedDrafts"])
        self.assertEqual(len(checks), summary["priorityChecks"])
        self.assertTrue(all((item["id"], item["sense"]) in drafts for item in checks))
        self.assertIn("父亲", drafts[2399890, 1]["zh"])
        self.assertIn("耳塞", drafts[2399890, 2]["zh"])
