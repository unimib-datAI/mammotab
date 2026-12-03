import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.extraction import ExtractionOptions, extract_tables
from utilities.tables import body, remove_result_navigation
from utilities.wikimedia_snapshots import WikipediaPage


class MatchSideTests(unittest.TestCase):
    def test_match_sides_stay_literal_and_named_stadia_keep_their_annotations(self):
        fixtures = """{| class="wikitable"
! Opponent !! Venue !! Result F-A
|-
| [[Alpha]] || [[Alpha Ground|A]] || 3–2
|-
| [[Bravo]] || [[Bravo Ground|Away]] || 0–1
|-
| [[Charlie]] || [[Charlie Ground|Neutral]] || 2–2
|}

{| class="wikitable"
! Team !! Stadium
|-
| [[Alpha]] || [[Alpha Ground]]
|-
| [[Bravo]] || [[Bravo Ground]]
|-
| [[Charlie]] || [[Charlie Ground]]
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            teams = ("Alpha", "Bravo", "Charlie")
            grounds = tuple(f"{name} Ground" for name in teams)
            write_snapshot(snapshot, [
                *[item(f"Q{i}", {"enwiki": name}, {"P115": [statement(f"Q{i + 3}")]})
                  for i, name in enumerate(teams, 1)],
                *[item(f"Q{i}", {"enwiki": name}, {"P31": [statement("Q10")]})
                  for i, name in enumerate(grounds, 4)],
                item("Q10"),
            ])
            write_wikipedia(wikipedia, [(100, "Fixtures and home grounds", fixtures, None)] + [
                (i, label, "", None) for i, label in enumerate(teams + grounds, 1)
            ])
            output = root / "dataset"
            for result in (cli("index", snapshot, index),
                           cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)):
                self.assertEqual(result.returncode, 0, result.stderr)

            matches = "enwiki-100-1"
            directory = "enwiki-100-2"
            table = json.loads((output / "json" / f"{matches}.json").read_text())
            self.assertEqual([row[1] for row in body(table, "text")], ["A", "Away", "Neutral"])
            for field, value in (("link", ""), ("entity", ""), ("types", []), ("link_status", "unlinked")):
                self.assertEqual([row[1] for row in body(table, field)], [value] * 3)
            self.assertEqual(table["col_type_perfect"][1], "")
            self.assertEqual(table["stats"]["nils"], 0)
            self.assertEqual(read_csv(output / "gt/CPA_mammotab_gt.csv"), [[directory, "0", "1", "P115"]])
            cea = read_csv(output / "gt/CEA_mammotab_gt.csv")
            self.assertTrue(any(row[0] == directory and row[2] == "1" for row in cea))
            self.assertFalse(any(row[0] == matches and row[2] == "1" for row in cea))
            cta = read_csv(output / "gt/CTA_mammotab_gt.csv")
            self.assertIn([matches, "1", "UNKNOWN"], cta)
            self.assertIn([directory, "1", "http://www.wikidata.org/entity/Q10"], cta)

    def test_side_labels_in_headerless_results_keep_separate_named_grounds(self):
        fixtures = """{| class="wikitable"
| Versus || H / A || Venue
|-
| [[Alpha]] || [[Alpha Ground|(H)]] || [[Alpha Ground]]
|-
| [[Bravo]] || [[Bravo Ground|A]] || [[Bravo Ground]]
|-
| [[Charlie]] || [[Charlie Ground|N]] || [[Charlie Ground]]
|}
"""
        page = WikipediaPage("100", "Fixtures", fixtures, None, "0")
        [(_, table)] = extract_tables(page, "enwiki", ExtractionOptions())
        cleaned = remove_result_navigation(table)
        self.assertEqual(cleaned["text"], table["text"])
        self.assertEqual([row[1:] for row in cleaned["link"][1:]], [
            ["", "Alpha_Ground"], ["", "Bravo_Ground"], ["", "Charlie_Ground"],
        ])
