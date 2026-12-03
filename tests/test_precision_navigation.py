import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia


class NavigationPrecisionTests(unittest.TestCase):
    def test_actor_cta_uses_occupations_without_changing_cell_types(self):
        source = """{| class="wikitable"
! Character !! Actor
|-
| First || [[Alpha]]
|-
| Second || [[Beta]]
|-
| Third || [[Gamma]]
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            actors = ("Alpha", "Beta", "Gamma")
            entries = [
                item(f"Q{i}", {"enwiki": label}, {"P31": [statement("Q5")], "P106": [statement(role)]})
                for i, (label, role) in enumerate(zip(actors, ("Q33999", "Q30", "Q33999")), 1)
            ] + [item("Q5"), item("Q30", claims={"P279": [statement("Q33999")]})]
            write_snapshot(snapshot, [*entries, item("Q33999")])
            write_wikipedia(wikipedia, [(100, "Works", source, None)] + [
                (i, title, "", None) for i, title in enumerate(actors, 1)
            ])
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            generated = cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)
            self.assertEqual(generated.returncode, 0, generated.stderr)

            name = "enwiki-100-1"
            table = json.loads((output / "json" / f"{name}.json").read_text())
            self.assertEqual([row[1] for row in table["types"][1:]], [["Q5"]] * 3)
            self.assertEqual(table["col_type_basis"], {"1": "P106"})
            self.assertIn(["Q33999", 1.0], table["col_types"][1])
            self.assertIn([name, "1", "http://www.wikidata.org/entity/Q33999"],
                          read_csv(output / "gt/CTA_mammotab_gt.csv"))

            write_snapshot(snapshot, entries)
            index_without_actor_type = root / "items-without-actor-type.sqlite"
            indexed = cli("index", snapshot, index_without_actor_type)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            fallback = root / "dataset-without-actor-type"
            generated = cli("run", "--complete-wiki", "--index", index_without_actor_type, "--output", fallback, wikipedia)
            self.assertEqual(generated.returncode, 0, generated.stderr)
            table = json.loads((fallback / "json" / f"{name}.json").read_text())
            self.assertNotIn("col_type_basis", table)
            self.assertEqual(table["col_types"][1], [["Q5", 1.0]])
            self.assertEqual(table["col_type_perfect"][1], "Q5")

    def test_industry_correction_exports_the_sector_and_does_not_make_its_own_cpa(self):
        source = """{| class="wikitable"
! Company !! Industry
|-
| [[Alpha]] || [[Electronics]]
|-
| [[Beta]] || [[Electronics]]
|-
| [[Gamma]] || [[Fossil fuel|Oil and gas]]
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            titles = ("Alpha", "Beta", "Gamma", "Electronics", "Fossil fuel")
            write_snapshot(snapshot, [
                item("Q1", {"enwiki": "Alpha"}, {"P452": [statement("Q30")]}),
                item("Q2", {"enwiki": "Beta"}, {"P452": [statement("Q30")]}),
                item("Q3", {"enwiki": "Gamma"}, {"P452": [statement("Q31")]}),
                item("Q4", {"enwiki": "Electronics"}, {"P31": [statement("Q11862829")]}),
                item("Q5", {"enwiki": "Fossil fuel"}, {"P31": [statement("Q140478661")]}),
                item("Q30", claims={"P31": [statement("Q136653105")]}, labels={"en": "electronics industry"}),
                item("Q31", claims={"P31": [statement("Q136653105")]}, labels={"en": "petroleum industry"},
                     aliases={"en": ["oil and gas industry"]}),
                item("Q136653105"),
            ])
            write_wikipedia(wikipedia, [(100, "Works", source, None)] + [
                (i, title, "", None) for i, title in enumerate(titles, 1)
            ])
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            generated = cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)
            self.assertEqual(generated.returncode, 0, generated.stderr)

            table = json.loads((output / "json/enwiki-100-1.json").read_text())
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q30", "Q30", "Q31"])
            self.assertEqual([row[1] for row in table["link"][1:]], ["Electronics", "Electronics", "Fossil_fuel"])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["row_p452"] * 3)
            self.assertEqual(table["col_type_perfect"][1], "Q136653105")
            self.assertEqual(table["stats"]["industry_disambiguations"], 3)
            self.assertEqual(table["stats"]["entities_inferred"], 0)
            self.assertEqual(read_csv(output / "gt/CPA_mammotab_gt.csv"), [])

    def test_subtotal_filter_keeps_linked_works_and_artists_called_total(self):
        from utilities.extraction import ExtractionOptions, extract_tables
        from utilities.tables import body, filter_table
        from utilities.wikimedia_snapshots import WikipediaPage

        source = """{| class="wikitable"
! Date !! Album !! Artist
|-
| January 1 || [[Alpha]] || [[One]]
|-
| January 2 || [[Beta]] || [[Two]]
|-
| January 30 || [[Total (Total album)|Total]] || [[Total (band)|Total]]
|-
| January 31 || Subtotal || January total
|}
"""
        page = WikipediaPage("100", "Albums released", source, None, "0")
        [(_, table)] = extract_tables(page, "enwiki", ExtractionOptions())
        filtered = filter_table(table, "en")
        self.assertEqual(body(filtered, "text"), [
            ["January 1", "Alpha", "One"], ["January 2", "Beta", "Two"], ["January 30", "Total", "Total"],
        ])
        self.assertEqual(body(filtered, "link")[-1], ["", "Total_(Total_album)", "Total_(band)"])

    def test_locality_qualifiers_preserve_the_primary_link(self):
        from utilities.extraction import ExtractionOptions, extract_tables
        from utilities.wikimedia_snapshots import WikipediaPage

        source = """{| class="wikitable"
! Team !! Location !! Other
|-
| [[Alpha]] || [[Manchester]] {{small|([[Bradford, Manchester|Bradford]])}} || [[Foo]] {{small|([[Bar]])}}
|-
| [[Beta]] || [[Manchester]] ([[Bradford]]) || Other
|-
| [[Gamma]] || [[Manchester]] {{nowrap|[[Bradford]]}} || Other
|-
| [[Delta]] || Manchester {{opaque|[[London|Manchester]]}} || Other
|-
| [[Epsilon]] || {{small|[[Bradford]]}} || Other
|}
"""
        page = WikipediaPage("100", "Football teams", source, None, "0")
        [(_, table)] = extract_tables(page, "enwiki", ExtractionOptions())
        self.assertEqual(table["text"][1], ["Alpha", "Manchester", "Foo"])
        self.assertEqual([row[1] for row in table["link"][1:]], ["Manchester", "", "", "", "Bradford"])
        self.assertEqual(table["link"][1][2], "")

    def test_equal_display_values_preserve_distinct_authored_entities(self):
        from utilities.extraction import ExtractionOptions, extract_tables
        from utilities.tables import body, filter_table
        from utilities.wikimedia_snapshots import WikipediaPage

        source = """{| class="wikitable"
! Club !! Home city
|-
| [[Alpha Club|Alpha]] || [[Alpha City]]
|-
| [[Beta Club|Beta]] || [[Beta City]]
|-
|[[CB Collado Villalba|Collado Villalba]]
| [[Collado Villalba]]
|-
| colspan="2" | [[Division champions]]
|}
"""
        page = WikipediaPage("100", "Basketball teams", source, None, "0")
        [(_, table)] = extract_tables(page, "enwiki", ExtractionOptions())
        filtered = filter_table(table, "en")
        self.assertEqual(body(filtered, "text")[-1], ["Collado Villalba", "Collado Villalba"])
        self.assertEqual(body(filtered, "link")[-1], ["CB_Collado_Villalba", "Collado_Villalba"])
        self.assertEqual(len(body(filtered, "text")), 3)

    def test_headerless_election_campaign_buttons_are_navigation(self):
        from utilities.tables import remove_campaign_navigation

        values = [["Ally", "Bea", "Cai"], ["Campaign", "Campaign", "Campaign"]]
        links = [["Ally", "Bea", "Cai"], ["Ally#1972_presidential_campaign", "Bea_1972_presidential_campaign", "Cai#Life"]]
        table = {"source": {"wiki": "enwiki", "title": "1972 United States presidential election"},
                 "header": [], "text": values, "link": links, "cell_types": [["TEXT"] * 3 for _ in values]}
        cleaned = remove_campaign_navigation(table)
        self.assertEqual(cleaned["text"], [values[0]])
        self.assertEqual(cleaned["link"], [links[0]])
        self.assertEqual(table["text"], values)
        self.assertIs(remove_campaign_navigation({**table, "header": [values[0]]})["text"], values)
        self.assertIs(remove_campaign_navigation({**table, "source": {"wiki": "enwiki", "title": "Campaign films"}})["text"],
                      values)

    def test_unlinked_origins_require_an_exact_title_and_one_fact(self):
        source = """{| class="wikitable"
! Work !! Country of origin
|-
| [[Alpha]] || Canada
|-
| [[Beta]] || Japan
|-
| [[Gamma]] || Canada
|-
| [[Delta]] || Canada
|-
| [[Epsilon]] || U.S.
|-
| [[Zeta]] || Japan
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            works = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta")
            places = ("Canada", "Japan", "United States")
            origins = [("Q10",), ("Q11",), ("Q10", "Q11"), ("Q11",), ("Q12",), ()]
            items = [item(f"Q{i}", {"enwiki": label}, {"P495": [statement(qid) for qid in values]})
                     for i, (label, values) in enumerate(zip(works, origins), 1)]
            items.extend(item(f"Q{i}", {"enwiki": label}, {"P31": [statement("Q20")]})
                         for i, label in enumerate(places, 10))
            write_snapshot(snapshot, items)
            write_wikipedia(wikipedia, [(100, "Works", source, None), (90, "U.S.", "", "United States")] + [
                (i, label, "", None) for i, label in enumerate(works + places, 1)
            ])
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            generated = cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)
            self.assertEqual(generated.returncode, 0, generated.stderr)

            name = "enwiki-100-1"
            table = json.loads((output / "json" / f"{name}.json").read_text())
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q10", "Q11", "", "", "", ""])
            self.assertEqual([row[1] for row in table["link"][1:]], [""] * 6)
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["row_p495"] * 2 + ["unlinked"] * 4)
            self.assertEqual(table["types"][1][1], ["Q20"])
            self.assertEqual(table["col_type_perfect"][1], "")
            self.assertEqual(table["stats"]["entities_found"], 6)
            self.assertEqual(table["stats"]["entities_inferred"], 2)
            self.assertEqual(table["stats"]["entities_not_found"], 0)
            self.assertEqual(table["stats"]["nils"], 0)
            summary = json.loads((output / "mammostats_semtab.json").read_text())
            self.assertEqual(summary["entities_inferred"], 2)
            self.assertEqual([row for row in read_csv(output / "gt/CEA_mammotab_gt.csv") if row[2] == "1"], [
                [name, "0", "1", "http://www.wikidata.org/entity/Q10"],
                [name, "1", "1", "http://www.wikidata.org/entity/Q11"],
            ])
            self.assertEqual(read_csv(output / "gt/CPA_mammotab_gt.csv"), [])

    def test_sections_identify_specific_entities_and_lists_need_explicit_mentions(self):
        source = """{| class="wikitable"
! Place !! Mention
|-
| [[Alpha]] || [[List of roles#Marty|Marty]]
|-
| [[Beta]] || [[List of shipwrecks in June 1917#2 June|Hafursfjord]]
|-
| [[Gamma]] || [[List of shipwrecks in June 1917]]
|-
| [[Delta]] || [[Hafursfjord]]
|-
| [[Epsilon]] || [[RAM Racing (disambiguation)|RAM Racing]]
|-
| [[Zeta]] || [[RAM Racing (disambiguation)]]
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            places = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta")
            items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(places, 1)]
            items.extend([
                item("Q10", {"enwiki": "List of roles"}, {"P31": [statement("Q13406463")]}),
                item("Q11", {"enwiki": "Marty (character)"}, labels={"en": "Marty"}),
                item("Q12", {"enwiki": "List of shipwrecks in June 1917"},
                     {"P31": [statement("Q13406463")]}),
                item("Q13", {"enwiki": "RAM Racing (disambiguation)"}, {"P31": [statement("Q4167410")]},
                     {"en": ["RAM Racing (disambiguation)"]}, {"en": "RAM Racing"}),
            ])
            write_snapshot(snapshot, items)
            write_wikipedia(wikipedia, [(100, "Works", source, None)] + [
                (i, label, "", None) for i, label in enumerate(places, 1)
            ] + [
                (10, "List of roles", "", None),
                (11, "Marty (character)", "#REDIRECT [[List of roles#Marty]]", "List of roles"),
                (12, "List of shipwrecks in June 1917", "", None),
                (13, "Hafursfjord", "", "List of shipwrecks in June 1917#2 June"),
                (14, "RAM Racing (disambiguation)", "", None),
            ])
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            generated = cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)
            self.assertEqual(generated.returncode, 0, generated.stderr)

            data = json.loads((output / "json/enwiki-100-1.json").read_text())
            self.assertEqual([row[1] for row in data["entity"][1:]], ["Q11", "", "Q12", "", "", "Q13"])
            self.assertEqual([row[1] for row in data["link_status"][1:]],
                             ["section", "unresolved", "title", "unresolved", "unresolved", "title"])

    def test_annual_result_shorthand_does_not_name_the_competition(self):
        source = """{| class="wikitable"
| Tournament || 2020 || 2021 || 2022
|-
| [[Series A]] || [[2020 Series A|DNF]] || [[2021 Series A|2R]] || [[2022 Series A|7]]
|-
| [[Series B]] || [[2020 Series A|3rd]] || [[2021 Series A|Q1]] || [[2022 Series A|W]]
|-
| [[Series C]] || [[2020 Series A|9]] || [[2021 Series A|SF]] || [[2022 Series A|F]]
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            titles = ("Series A", "Series B", "Series C", "2020 Series A", "2021 Series A", "2022 Series A")
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(titles, 1)])
            write_wikipedia(wikipedia, [(100, "Works", source, None)] + [
                (i, title, "", None) for i, title in enumerate(titles, 1)
            ])
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            generated = cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)
            self.assertEqual(generated.returncode, 0, generated.stderr)

            table = json.loads((output / "json/enwiki-100-1.json").read_text())
            self.assertEqual(table["text"][1], ["Series A", "DNF", "2R", "7"])
            self.assertEqual(table["entity"][1], ["Q1", "", "", ""])
            self.assertTrue(all(row[2] == "0" for row in read_csv(output / "gt/CEA_mammotab_gt.csv")))
            self.assertEqual(read_csv(output / "gt/CPA_mammotab_gt.csv"), [])
