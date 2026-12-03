import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia


class RugbyPositionTests(unittest.TestCase):
    def test_section_and_visible_role_disambiguate_the_rugby_league_position(self):
        source = """{| class="wikitable"
! Player !! Position !! Note
|-
| [[Alpha]] || [[Rugby league positions#Centre|CE]] || First
|-
| [[Beta]] || [[Rugby league positions#Prop|Prop]] || [[Rugby league positions#Prop|Prop]]
|-
| [[Gamma]] || [[Rugby league positions#Prop|CE]] || Third
|-
| [[Delta]] || [[Rugby league positions]] || Fourth
|-
| [[Epsilon]] || [[Rugby league positions#Second-row|Second row]] || Fifth
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            players = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon")
            roles = [
                item("Q2105663", {"enwiki": "Rugby league positions"}),
                item("Q31", labels={"en": "centre"}, claims={"P31": [statement("Q2105663")],
                     "P641": [statement("Q10962")]}),
                item("Q32", labels={"en": "centre"}, claims={"P31": [statement("Q2105663")],
                     "P641": [statement("Q10962"), statement("Q5849")]}),
                item("Q33", labels={"en": "prop"}, claims={"P31": [statement("Q1781513")],
                     "P641": [statement("Q10962")]}),
                item("Q34", labels={"en": "prop"}, claims={"P31": [statement("Q5")],
                     "P641": [statement("Q10962")]}),
                item("Q35", labels={"en": "second row"}, claims={"P31": [statement("Q2105663")]}),
            ]
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(players, 1)] + roles)
            write_wikipedia(wikipedia, [(100, "Fixtures", source, None)] + [
                (i, title, "", None) for i, title in enumerate((*players, "Rugby league positions"), 1)
            ])
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            generated = cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)
            self.assertEqual(generated.returncode, 0, generated.stderr)

            name = "enwiki-100-1"
            table = json.loads((output / "json" / f"{name}.json").read_text())
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q31", "Q33", "", "Q2105663", "Q35"])
            self.assertEqual([row[1] for row in table["link_status"][1:]],
                             ["section_role", "section_role", "unresolved", "title", "section_role"])
            self.assertEqual(table["entity"][2][2], "Q2105663")
            self.assertEqual(table["stats"]["nils"], 0)
            self.assertIn([name, "0", "1", "http://www.wikidata.org/entity/Q31"],
                          read_csv(output / "gt/CEA_mammotab_gt.csv"))
