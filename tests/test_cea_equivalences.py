import copy
import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

from utilities import cea_equivalences as cea


CELLS = [
    ("enwiki-65265844-36", 8, 1),
    ("enwiki-79776255-8", 8, 1),
    ("enwiki-80452962-1", 79, 0),
    ("enwiki-83576779-1", 19, 1),
]


def example(i, j):
    def matrix(value):
        return [[""] * (j + 1) for _ in range(i + 2)] + [[""] * j + [value]]
    return dict(header=[["a"], ["b"]], text=matrix("Lily Crosthwaite"), link=matrix("Lily_Crosthwaite"),
                link_status=matrix("llm"), entity=matrix("Q105718143"))


class CEAEquivalenceTests(unittest.TestCase):
    def setUp(self):
        self.index = Mock()
        self.index.names.return_value = ("Lily Crosthwaite",)
        self.index.has_item.return_value = True
        self.meta = dict(wiki="enwiki", quality={"profile": "enwiki-20261101"}, llm_model="qwen.gguf",
                         wikidata_snapshot="wikidata-20261123-all.json.bz2",
                         wikipedia_dumps=["enwiki-2026-11-01-p1p2.xml.bz2"])
        self.review = cea.ReviewedCEA()
        for name, i, j in CELLS:
            self.review.observe(name, example(i, j))

    def test_scoped_alternatives_and_idempotence(self):
        self.review.publish(self.meta, self.index)
        rules = cea.scoring_rules(self.meta)
        self.assertEqual(len(rules), 4)
        for prefix in ("", "http://www.wikidata.org/entity/", "https://www.wikidata.org/entity/"):
            rows = [[t, str(i), str(j), prefix + "Q141872481"] for t, i, j in CELLS]
            out = list(cea.normalize(rows, rules))
            self.assertEqual(out, [row[:3] + [prefix + "Q105718143"] for row in rows])
            self.assertEqual(list(cea.normalize(out, rules)), out)

    def test_no_global_rewrite(self):
        self.review.publish(self.meta, self.index)
        name = CELLS[0][0]
        rows = [[name, "9", "1", "Q141872481"], [name, "8", "0", "Q141872481"],
                ["other", "8", "1", "Q141872481"]]
        rows += [[name, "8", "1", val] for val in ("UNKNOWN", "NIL", "Q1", "Q1418724810", "Q105718143")]
        self.assertEqual(list(cea.normalize(rows, cea.scoring_rules(self.meta))), rows)
        self.assertEqual(cea.scoring_rules({}), {})

    def test_deterministic_release_preserves_the_four_reviewed_alternatives(self):
        manifest = self.meta | dict(llm_model=None, column_evidence_policy="column-evidence-v2")
        review = cea.ReviewedCEA()
        for name, i, j in CELLS:
            table = example(i, j)
            table["link_status"][-1][j] = "column_evidence"
            review.observe(name, table)
        review.publish(manifest, self.index)
        self.review.publish(self.meta, self.index)
        self.assertEqual(cea.scoring_rules(manifest), cea.scoring_rules(self.meta))
        with self.assertRaises(ValueError):
            cea.scoring_rules(manifest | dict(column_evidence_policy="unreviewed-policy"))

    def test_wrong_snapshot_or_no_model(self):
        for change in (dict(wiki="frwiki"), dict(wikidata_snapshot="older"), dict(wikipedia_dumps=["later"]),
                       dict(llm_model=None), dict(quality={})):
            manifest = self.meta | change
            self.review.publish(manifest, self.index)
            self.assertNotIn("cea_equivalences", manifest)

    def test_guard_cell_contents_and_body_offset(self):
        name, i, j = CELLS[0]
        for field in ("text", "link", "link_status", "entity"):
            table = example(i, j)
            table[field][-1][j] = "other"
            review = cea.ReviewedCEA()
            review.observe(name, table)
            review.observe(name, example(0, 0))
            review.publish(self.meta, self.index)
            self.assertNotIn("cea_equivalences", self.meta)

    def test_only_observed_tables_and_no_mutation(self):
        review = cea.ReviewedCEA()
        name, i, j = CELLS[-1]
        rows = [("unrelated", {}), (name, example(i, j))]
        original = copy.deepcopy(rows)
        self.assertEqual(list(review.tables(iter(rows))), original)
        review.publish(self.meta, self.index)
        self.assertEqual(list(cea.scoring_rules(self.meta)), [(name, "19", "1")])

    def test_missing_or_unrelated_candidate(self):
        self.index.has_item.side_effect = lambda q: q != "Q141872481"
        with self.assertRaises(ValueError):
            self.review.publish(self.meta, self.index)
        self.index.has_item.side_effect = None
        self.index.names.return_value = ("Other",)
        with self.assertRaises(ValueError):
            self.review.publish(self.meta, self.index)

    def test_inconsistent_manifest_or_submission(self):
        self.review.publish(self.meta, self.index)
        entry = self.meta["cea_equivalences"][0]
        for bad in ([entry, entry], [entry | {"column": True}], [entry | {"row": 9}],
                    [entry | {"alternative": "Q2"}], [entry | {"canonical": "Q1"}]):
            with self.assertRaises(ValueError):
                cea.scoring_rules(self.meta | {"cea_equivalences": bad})
        with self.assertRaises(ValueError):
            list(cea.normalize([["x", "1", "2"]], {}))

    def test_submission_cli(self):
        self.review.publish(self.meta, self.index)
        with tempfile.TemporaryDirectory() as path:
            meta, src, dst = (Path(path) / f for f in ("manifest.json", "in.csv", "out.csv"))
            meta.write_text(json.dumps(self.meta))
            src.write_text("enwiki-80452962-1,79,0,Q141872481\nother,79,0,Q141872481\n")
            command = [sys.executable, "-B", cea.__file__, meta, src, dst]
            subprocess.run(command, check=True)
            with dst.open(newline="") as stream:
                self.assertEqual(list(csv.reader(stream)), [["enwiki-80452962-1", "79", "0", "Q105718143"],
                                                           ["other", "79", "0", "Q141872481"]])
            self.assertNotEqual(subprocess.run(command, capture_output=True).returncode, 0)
