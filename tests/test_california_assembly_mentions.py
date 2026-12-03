import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.california_assembly_mentions import california_member_district_redirect


SOURCE = "California's 21st State Assembly district"
OTHER = "California's 4th State Assembly district"
MEMBER = "Joseph P. Gilmore"


class CaliforniaAssemblyMentionTests(unittest.TestCase):
    def test_requires_exact_archived_district_role_and_preserves_known_district_names(self):
        def conflicts(*, title=MEMBER, text=MEMBER, source=SOURCE, header="Assembly members", anchor="",
                      source_exists=True, destination=OTHER, district_types=("Q5020994",)):
            records = {source: (source, source_exists), title: (destination, bool(destination))}
            return california_member_district_redirect(
                header, text, source, title, anchor, "Q12",
                resolve=lambda key: records[key], types=lambda _: district_types,
                names=lambda _: (OTHER, "Lower House Seat"),
            )

        self.assertTrue(conflicts())
        self.assertTrue(conflicts(header="Member", destination=SOURCE))
        for kwargs in (
            {"header": "District"}, {"source": "List of elections"}, {"anchor": "Further reading"},
            {"source_exists": False}, {"destination": ""}, {"destination": MEMBER},
            {"title": OTHER}, {"text": "Fourth Assembly District"}, {"text": "CA-4"},
            {"text": "Lower House Seat"}, {"district_types": ("Q5",)},
            {"district_types": ("Q5", "Q5020994")},
        ):
            with self.subTest(kwargs=kwargs):
                self.assertFalse(conflicts(**kwargs))

    def test_offline_export_abstains_for_district_context_but_keeps_human_and_district_mentions(self):
        raw = """{| class="wikitable"
! Assembly members !! Counties represented
|-
| [[Joseph P. Gilmore]] || [[San Francisco County]]
|-
| [[John Evangelist Frazier]] || [[Calaveras County]]
|-
| [[Jane Member]] || [[Solano County]]
|-
| [[Historical Member]] || [[Calaveras County]]
|-
| [[Specific Member]] || [[Solano County]]
|-
| [[Old district title|Lower House Seat]] || [[San Francisco County]]
|-
| [[California's 4th State Assembly district|Fourth Assembly District]] || [[Calaveras County]]
|}
"""
        counties = ("San Francisco County", "Calaveras County", "Solano County")
        district = {"P31": [statement("Q5020994")]}
        human = {"P31": [statement("Q5")]}
        entities = [
            item("Q10", {"enwiki": SOURCE}, district, aliases={"en": ["Lower House Seat"]}),
            item("Q20", {"enwiki": OTHER}, district),
            item("Q30", {"enwiki": "Jane Member"}, human),
            item("Q35", {"enwiki": "Specific Member"}, human, labels={"en": "Specific Member"}),
            item("Q5"), item("Q5020994"),
        ] + [item(f"Q{index}", {"enwiki": county}) for index, county in enumerate(counties, 40)]
        pages = [
            (100, SOURCE, raw, None), (2, OTHER, "", None),
            (3, MEMBER, "", SOURCE), (4, "John Evangelist Frazier", "", OTHER),
            (5, "Jane Member", "", None), (6, "Historical Member", "", "Jane Member"),
            (7, "Specific Member", "", SOURCE), (8, "Old district title", "", SOURCE),
        ] + [(index, title, "", None) for index, title in enumerate(counties, 40)]

        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, dump, output = root / "items.bz2", root / "items.sqlite", root / "wiki.xml", root / "dataset"
            write_snapshot(snapshot, entities)
            write_wikipedia(dump, pages, wiki="enwiki")
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            exported = cli("run", "--complete-wiki", "--index", index, "--output", output, dump)
            self.assertEqual(exported.returncode, 0, exported.stderr)
            table = json.loads((output / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([row[0] for row in table["entity"][1:]], ["", "", "Q30", "Q30", "Q35", "Q10", "Q20"])
            self.assertEqual([row[0] for row in table["link_status"][1:]],
                             ["unresolved", "unresolved", "title", "redirect", "redirect_title", "redirect", "title"])
            self.assertEqual(table["link"][1][0], "Joseph_P._Gilmore")
            self.assertEqual(table["link"][2][0], "John_Evangelist_Frazier")
            self.assertIn(["enwiki-100-1", "0", "0", "UNKNOWN"], read_csv(output / "gt" / "CEA_mammotab_gt.csv"))


if __name__ == "__main__":
    unittest.main()
