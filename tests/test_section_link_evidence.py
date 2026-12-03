import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import write_wikipedia
from utilities.section_link_evidence import by_election_district_redirect, by_election_self_navigation


class ByElectionSelfNavigationTests(unittest.TestCase):
    def test_exact_constituency_label_and_separate_host_are_required(self):
        host = "By-elections to the 41st Canadian Parliament"
        self.assertTrue(by_election_self_navigation(" By-election ", "East— North", host, host, "East—North"))
        self.assertFalse(by_election_self_navigation("Month", "East", host, host, "East"))
        self.assertFalse(by_election_self_navigation("By-election", "North", host, host, "East"))
        self.assertFalse(by_election_self_navigation("By-election", host, host, host, host))
        self.assertFalse(by_election_self_navigation("By-election", "East", host, "Another election", "East"))
        self.assertFalse(by_election_self_navigation("By-election", "East", "Election", "Election", "East"))

    def test_preserves_proven_sections_and_distinct_article_targets(self):
        host = "By-elections to the 41st Canadian Parliament"
        raw = f"""{{| class="wikitable"
! By-election !! Date
|-
| [[{host}#Genuine|Genuine]] || 2013
|-
| [[{host}#East—North|East— North]] || 2014
|-
| [[District South|South]] || 2015
|-
| [[Another election#West|West]] || 2016
|-
| [[{host}#Candidates|{host}]] || 2017
|-
| [[2006 District South by-election|District South]] || 2018
|}}
== Genuine ==
== East—North ==
== Candidates ==
"""
        entries = [
            item("Q1", {"enwiki": host}, {"P31": [statement("Q1057954")]}),
            item("Q2", {"enwiki": "Genuine by-election"}, {"P31": [statement("Q1057954")]}, labels={"en": "Genuine"}),
            item("Q3", {"enwiki": "District South"}, {"P31": [statement("Q17202187")]}),
            item("Q4", {"enwiki": "Another election"}, {"P31": [statement("Q1057954")]}),
        ]
        pages = [
            (100, host, raw, None),
            (2, "Genuine by-election", f"#REDIRECT [[{host}#Genuine]]", f"{host}#Genuine"),
            (3, "District South", "== 2006 by-election ==", None),
            (4, "Another election", "== West ==", None),
            (5, "2006 District South by-election", "#REDIRECT [[District South#2006 by-election]]",
             "District South#2006 by-election"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wiki = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, entries)
            write_wikipedia(wiki, pages)
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            exported = cli("run", "--complete-wiki", "--index", index, "--output", output, wiki)
            self.assertEqual(exported.returncode, 0, exported.stderr)
            table = json.loads((output / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([row[0] for row in table["entity"][1:]], ["Q2", "", "Q3", "Q4", "Q1", ""])
            self.assertEqual([row[0] for row in table["link_status"][1:]],
                             ["section", "unresolved", "title", "title", "title", "unresolved"])
            self.assertEqual(table["link"][2][0], "By-elections_to_the_41st_Canadian_Parliament#East—North")
            self.assertEqual(table["link"][6][0], "2006_District_South_by-election")

    def test_dated_event_redirect_cannot_be_substituted_with_its_district(self):
        def find(title="2006 Repentigny by-election", *, header="By-election", text="Repentigny", anchor="",
                 method="redirect", types=("Q17202187", "Q56061")):
            return by_election_district_redirect(header, text, title, anchor, method, hierarchy=types)

        self.assertTrue(find())
        self.assertTrue(find("2006 East—North by-election", text="East— North", types=("Q192611",)))
        self.assertFalse(find("Repentigny"))
        self.assertFalse(find("Repentigny (federal electoral district)"))
        self.assertFalse(find("2006 Repentigny"))
        self.assertFalse(find("2006 Repentigny by-election (federal)"))
        self.assertFalse(find(text="Another riding"))
        self.assertFalse(find(header="District"))
        self.assertFalse(find(anchor="Results"))
        for method in ("title", "section", "redirect_title"):
            with self.subTest(method=method):
                self.assertFalse(find(method=method))
        self.assertFalse(find(types=("Q56061",)))
        self.assertFalse(find(types=("Q192611", "Q1057954")))
        self.assertFalse(find(types=("Q17202187", "Q40231")))


if __name__ == "__main__":
    unittest.main()
