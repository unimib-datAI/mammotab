import csv
import gzip
from hashlib import sha256
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
import xml.etree.ElementTree as ET
from zipfile import ZipFile

from test_offline_index import cli, item, script, statement, write_snapshot


TABLE = """{| class="wikitable"
! Repeated !! Place !! Country
|-
| discard || [[Alpha]] || [[Exampleland]]
|-
| discard || [[Beta]] || [[Otherland]]
|-
| discard || [[Old Gamma|Gamma]] || [[Exampleland]]
|-
| discard || [[Missing]] || [[Otherland]]
|-
| discard || [[Page without an item]] || [[Exampleland]]
|-
| discard || [[wikt:External|External]] || [[Otherland]]
|}
"""


def write_wikipedia(path, pages, *, wiki=None):
    root = ET.Element("mediawiki", xmlns="http://www.mediawiki.org/xml/export-0.11/")
    if wiki:
        ET.SubElement(ET.SubElement(root, "siteinfo"), "dbname").text = wiki
    for number, title, text, redirect, *namespace in pages:
        page = ET.SubElement(root, "page")
        for field, value in [("title", title), ("ns", namespace[0] if namespace else "0"), ("id", str(number))]:
            ET.SubElement(page, field).text = value
        if redirect:
            ET.SubElement(page, "redirect", title=redirect)
        revision = ET.SubElement(page, "revision")
        ET.SubElement(revision, "id").text = str(1000 + number)
        ET.SubElement(revision, "text").text = text
    ET.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        return list(csv.reader(stream))


class OfflinePipelineTests(unittest.TestCase):
    def assert_success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_complete_catalog_rejects_later_sitelinks_including_colon_titles(self):
        source = """{| class="wikitable"
! Name !! Title
|-
| [[Alpha]] || [[Series: Present]]
|-
| [[Beta]] || [[Series: Future]]
|-
| [[Gamma]] || [[Future article]]
|-
| [[Delta]] || [[Series: Former title]]
|}
"""
        names = ("Alpha", "Beta", "Gamma", "Delta")
        entries = [item(f"Q{i}", {"enwiki": name}) for i, name in enumerate(names, 1)] + [
            item("Q10", {"enwiki": "Series: Present"}),
            item("Q11", {"enwiki": "Series: Future"}),
            item("Q12", {"enwiki": "Future article"}),
        ]
        pages = [(100, "Credits", source, None)] + [(i, name, "", None) for i, name in enumerate(names, 1)] + [
            (10, "Series: Present", "", None),
            (20, "Series: Former title", "", "Series: Present"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wiki = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, entries)
            write_wikipedia(wiki, pages)
            self.assert_success(cli("index", snapshot, index))
            complete = root / "complete"
            self.assert_success(cli("run", "--complete-wiki", "--index", index, "--output", complete, wiki))
            table = json.loads((complete / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q10", "", "NIL", "Q10"])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["title", "unresolved", "nil", "redirect"])
            self.assertEqual(table["link"][2][1], "Series:_Future")
            self.assertEqual(table["stats"]["nils"], 1)

            partial = root / "partial"
            self.assert_success(cli("run", "--index", index, "--output", partial, wiki))
            table = json.loads((partial / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q10", "Q11", "Q12", "Q10"])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["title", "title", "title", "redirect"])

    def test_cta_drops_unindexed_types_without_rewriting_archived_cell_claims(self):
        source = """{| class="wikitable"
! Province !! Former name
|-
| [[Alpha]] || [[Old Alpha]]
|-
| [[Beta]] || [[Old Beta]]
|-
| [[Gamma]] || [[Old Gamma]]
|}
"""
        names = ("Alpha", "Beta", "Gamma", "Old Alpha", "Old Beta", "Old Gamma")
        entries = [
            item(f"Q{i}", {"enwiki": name}, {"P31": [statement("Q999"), *([statement("Q101")] if i < 4 else [])]})
            for i, name in enumerate(names, 1)
        ] + [item("Q101", claims={"P279": [statement("Q998")]})]
        pages = [(100, "Provinces", source, None)] + [(i, name, "", None) for i, name in enumerate(names, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wiki = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, entries)
            write_wikipedia(wiki, pages)
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--complete-wiki", "--index", index, "--output", output, wiki))
            name = "enwiki-100-1"
            data = json.loads((output / "json" / f"{name}.json").read_text())
            self.assertEqual(data["entity"][1:], [["Q1", "Q4"], ["Q2", "Q5"], ["Q3", "Q6"]])
            self.assertEqual(data["types"][1:], [[["Q101", "Q999"], ["Q999"]]] * 3)
            self.assertEqual(data["col_types"], [[["Q101", 1.0]], []])
            self.assertEqual(data["col_type_perfect"], ["Q101", ""])
            self.assertEqual(read_csv(output / "gt" / "CTA_mammotab_gt.csv"),
                             [[name, "0", "http://www.wikidata.org/entity/Q101"], [name, "1", "UNKNOWN"]])

    def test_build_annotated_dataset_from_raw_dumps(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "enwiki.xml"
            write_snapshot(snapshot, [
                item("Q1", {"enwiki": "Alpha"}, {"P31": [statement("Q20")], "P17": [statement("Q10")]},
                     {"en": ["Alfa"]}),
                item("Q2", {"enwiki": "Beta"}, {"P31": [statement("Q20")], "P17": [statement("Q11")]}),
                item("Q3", {"enwiki": "Gamma"}, {"P31": [statement("Q20")], "P17": [statement("Q10")]}),
                item("Q10", {"enwiki": "Exampleland"}, {"P31": [statement("Q21")]}),
                item("Q11", {"enwiki": "Otherland"}, {"P31": [statement("Q21")]}),
                item("Q20"), item("Q21"), item("Q99", {"enwiki": "Missing"}),
            ])
            write_wikipedia(wikipedia, [
                (100, "Places", TABLE, None), (1, "Alpha", "", None), (2, "Beta", "", None),
                (3, "Gamma", "", None), (4, "Old Gamma", "", "Gamma"),
                (10, "Exampleland", "", None), (11, "Otherland", "", None),
                (12, "Page without an item", "", None),
            ])
            result = cli("index", snapshot, index)
            self.assertEqual(result.returncode, 0, result.stderr)
            output = root / "dataset"
            result = cli("run", "--index", index, "--output", output, "--complete-wiki",
                         "--augment", "aliases=100", wikipedia)
            self.assertEqual(result.returncode, 0, result.stderr)

            table, = (output / "json").glob("*.json")
            data = json.loads(table.read_text())
            self.assertEqual(data["header"], [["Place", "Country"]])
            self.assertEqual(data["text"][1], ["Alfa", "Exampleland"])
            self.assertEqual(data["cells"][1], ["Alfa", "Alpha", "Exampleland", "Exampleland"])
            self.assertEqual(data["col_by_row"]["0"][0], "Alfa")
            self.assertEqual(data["entity"][1:], [
                ["Q1", "Q10"], ["Q2", "Q11"], ["Q3", "Q10"], ["NIL", "Q11"], ["", "Q10"], ["", "Q11"],
            ])
            self.assertEqual(data["tags"]["0"]["tags"]["col_type"], "NE")
            self.assertEqual(data["tags"]["0"]["nil_present"], True)
            self.assertEqual(data["stats"]["alias_added"], 1)

            name = table.stem
            data_rows = read_csv(output / "tables" / f"{name}.csv")
            self.assertEqual(data_rows[:2], [["col0", "col1"], ["Alfa", "Exampleland"]])
            cea = read_csv(output / "gt" / "CEA_mammotab_gt.csv")
            self.assertIn([name, "2", "0", "http://www.wikidata.org/entity/Q3"], cea)
            self.assertIn([name, "3", "0", "NIL"], cea)
            self.assertIn([name, "4", "0", "UNKNOWN"], cea)
            self.assertIn([name, "5", "0", "UNKNOWN"], cea)
            self.assertEqual(read_csv(output / "gt" / "CTA_mammotab_gt.csv")[-1],
                             [name, "1", "http://www.wikidata.org/entity/Q21"])
            self.assertEqual(read_csv(output / "gt" / "CPA_mammotab_gt.csv"),
                             [[name, "0", "1", "P17"]])
            self.assertEqual(read_csv(output / "target" / "CPA_mammotab_target.csv"),
                             [[name, "0", "1"]])
            stats = json.loads((output / "mammostats_semtab.json").read_text())
            self.assertEqual({key: stats[key] for key in ["n_tables", "rows", "cols", "nils", "alias_added"]},
                             {"n_tables": 1, "rows": 6, "cols": 2, "nils": 1, "alias_added": 1})

            compressed = root / "dataset.zip"
            self.assert_success(cli("run", "--index", index, "--output", compressed, "--zip", "--complete-wiki",
                                    "--augment", "aliases=100", wikipedia))
            with ZipFile(compressed) as archive:
                files = {path.relative_to(output).as_posix(): path for path in output.rglob("*") if path.is_file()}
                self.assertEqual(set(archive.namelist()), set(files))
                for member, path in files.items():
                    self.assertEqual(archive.read(member), path.read_bytes(), member)

            conflicts = root / "title-conflicts.txt"
            conflicts.write_text("Missing\nexampleland\n", encoding="utf-8")
            reconciled = root / "reconciled"
            self.assert_success(cli("run", "--index", index, "--output", reconciled, "--complete-wiki",
                                    "--wikipedia-title-conflicts", conflicts, wikipedia))
            reconciled_table = json.loads((reconciled / "json" / table.name).read_text())
            self.assertEqual(reconciled_table["entity"][4], ["", "Q11"])
            self.assertEqual(reconciled_table["link_status"][4][0], "unresolved")
            self.assertNotIn("nil_present", reconciled_table["tags"]["0"])
            self.assertIn([name, "3", "0", "UNKNOWN"], read_csv(reconciled / "gt" / "CEA_mammotab_gt.csv"))
            for task in ("CTA", "CPA"):
                path = Path("gt") / f"{task}_mammotab_gt.csv"
                self.assertEqual(read_csv(reconciled / path), read_csv(output / path))
            manifest = json.loads((reconciled / "manifest.json").read_text())
            self.assertEqual(manifest["wikipedia_title_conflicts"],
                             {"file": conflicts.name, "sha256": sha256(conflicts.read_bytes()).hexdigest()})

    def test_cea_targets_keep_links_in_columns_without_resolved_items(self):
        source = """{| class="wikitable"
! Place !! Name
|-
| [[Alpha]] || [[Missing A]]
|-
| [[Beta]] || [[Missing B]]
|-
| [[Gamma]] || Unlinked
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, [item(qid, {"enwiki": title}) for qid, title in (
                ("Q1", "Alpha"), ("Q2", "Beta"), ("Q3", "Gamma"),
            )])
            write_wikipedia(wikipedia, [(100, "Places", source, None)])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--index", index, "--output", output, wikipedia))

            cea = read_csv(output / "gt" / "CEA_mammotab_gt.csv")
            unknown = [row for row in cea if row[-1] == "UNKNOWN"]
            self.assertEqual(unknown, [
                ["enwiki-100-1", "0", "1", "UNKNOWN"], ["enwiki-100-1", "1", "1", "UNKNOWN"],
            ])
            self.assertEqual(read_csv(output / "target" / "CEA_mammotab_target.csv"), [row[:-1] for row in cea])

    def test_cell_cleaning_recovers_entity_links_from_visible_markup(self):
        source = """{| class="wikitable"
! Place !! Population
|-
| [[Alpha]]<sup>†</sup> || 10
|-
| <span style="color:blue; display: NONE !important;">[[Hidden]]</span>[[Beta]] || 20
|-
| {{nowrap|1={{small|[[Gamma]]<ref>[[Citation]]</ref>}}}} || 30
|-
| {{nowrap|Near [[Delta]]}} || 40
|-
| <span style="display: none; display: inline">[[Epsilon]]</span> || 50
|-
| {{sort|[[Hidden]]|{{nobreak|[[Zeta]]}}}} || 60
|-
| [[Eta]]<br>{{small|(translated title)}} || 70
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            titles = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta", "Eta", "Hidden", "Citation")
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(titles, 1)])
            write_wikipedia(wikipedia, [(100, "Places", source, None)])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--index", index, "--output", output, wikipedia))

            name = "enwiki-100-1"
            data = json.loads((output / "json" / f"{name}.json").read_text())
            self.assertEqual([row[0] for row in data["text"][1:]],
                             ["Alpha", "Beta", "Gamma", "Near Delta", "Epsilon", "Zeta", "Eta"])
            self.assertEqual([row[0] for row in data["link"][1:]],
                             ["Alpha", "Beta", "Gamma", "", "Epsilon", "Zeta", "Eta"])
            cea = read_csv(output / "gt" / "CEA_mammotab_gt.csv")
            self.assertEqual([row[-1].rsplit("/", 1)[-1] for row in cea if row[2] == "0"],
                             ["Q1", "Q2", "Q3", "UNKNOWN", "Q5", "Q6", "Q7"])

    def test_complete_snapshot_decodes_html_references_in_wikilink_titles(self):
        source = """{| class="wikitable"
! Place !! Population
|-
| [[Place&nbsp;One|First]] || 10
|-
| [[A&#38;B|Second]] || 20
|-
| [[C%26amp%3BD|Third]] || 30
|-
| [[A&notable;|Fourth]] || 40
|-
| [[Missing&nbsp;Place|Absent]] || 50
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            titles = ("Place One", "A&B", "C&D", "A&notable;")
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(titles, 1)])
            write_wikipedia(wikipedia, [(100, "Places", source, None)] + [
                (i, title, "", None) for i, title in enumerate(titles, 1)
            ])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia))

            data = json.loads((output / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([row[0] for row in data["entity"][1:]], ["Q1", "Q2", "Q3", "Q4", "NIL"])

    def test_redirect_keeps_a_specific_wikidata_sitelink(self):
        source = """{| class="wikitable"
! Person !! Population
|-
| [[Character Alpha]] || 10
|-
| [[Character Beta]] || 20
|-
| [[Uncertain alias]] || 30
|-
| [[Plain alias]] || 40
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            intentional = item("Q1", {"enwiki": "Character Alpha"})
            intentional["sitelinks"]["enwiki"]["badges"] = ["Q70894304"]
            write_snapshot(snapshot, [intentional, item("Q2", {"enwiki": "Character Beta"},
                          labels={"en": "Character Beta"}), item("Q3", {"enwiki": "Cast"}),
                          item("Q4", {"enwiki": "Uncertain alias"}, labels={"en": "Different name"})])
            write_wikipedia(wikipedia, [(100, "Works", source, None), (1, "Character Alpha", "", "Cast"),
                (2, "Character Beta", "", "Cast"), (3, "Cast", "", None),
                (4, "Uncertain alias", "", "Cast"), (5, "Plain alias", "", "Cast")])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia))

            name = Path("json/enwiki-100-1.json")
            modern = json.loads((output / name).read_text())
            self.assertEqual([row[0] for row in modern["entity"][1:]], ["Q1", "Q2", "Q3", "Q3"])
            self.assertEqual([row[0] for row in modern["link_status"][1:]],
                             ["redirect_title", "redirect_title", "redirect", "redirect"])

            with sqlite3.connect(index) as connection:
                connection.execute("DROP TABLE intentional_redirects")
                connection.execute("PRAGMA user_version=1")
            legacy = root / "legacy"
            self.assert_success(cli("run", "--complete-wiki", "--index", index, "--output", legacy, wikipedia))
            old_data = json.loads((legacy / name).read_text())
            self.assertEqual([row[0] for row in old_data["entity"][1:]], ["Q3", "Q2", "Q3", "Q3"])

    def test_numeric_scores_keep_text_without_section_entity(self):
        source = """{| class="wikitable"
! Place !! Result
|-
| [[Alpha]] || [[Tournament#Group|8–0]]
|-
| [[Beta]] || [[Tournament#Group|0–1]]
|-
| [[Gamma]] || [[Tournament#Group|0–0]]
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            titles = ("Alpha", "Beta", "Gamma", "Tournament")
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(titles, 1)])
            write_wikipedia(wikipedia, [(100, "Works", source, None)])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--index", index, "--output", output, wikipedia))

            data = json.loads((output / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([row[1] for row in data["text"][1:]], ["8-0", "0-1", "0-0"])
            self.assertEqual([row[1] for row in data["link"][1:]], ["", "", ""])
            self.assertEqual([row[2] for row in read_csv(output / "gt" / "CEA_mammotab_gt.csv")], ["0"] * 3)

    def test_extracts_flag_and_sortname_links_from_template_only_tables(self):
        source = """{| class="wikitable"
! Country !! Count
|-
| {{flag|GBR}} || 10
|-
| {{flag|FRA|name=FR}} || 20
|-
| {{flag_country|ITA}} || 30
|}
{| class="wikitable"
! Person !! Count
|-
| {{sortname|Ada|Lovelace}} || 10
|-
| {{flag|GBR}} [[Grace Hopper (person)|Grace Hopper]] || 20
|-
| {{sortname|Alan|Turing|dab=mathematician}} || 30
|-
| {{sortname|Katherine|Johnson|nolink=1}} || 40
|-
| {{sortname|first=Grace|last=Hopper|link=Grace Hopper (person)}} || 50
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            templates = root / "templates.xml"
            countries = (("GBR", "United Kingdom"), ("FRA", "France"), ("ITA", "Italy"))
            people = ("Ada Lovelace", "Grace Hopper (person)", "Alan Turing (mathematician)")
            titles = [target for _, target in countries] + list(people)
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(titles, 1)])
            write_wikipedia(wikipedia, [(100, "Works", source, None)] + [
                (i, title, "", None) for i, title in enumerate(titles, 1)
            ])
            data = []
            for i, (code, target) in enumerate(countries, 200):
                canonical = f"Template:Country data {target}"
                data.append((i, f"Template:Country data {code}", "", canonical, "10"))
                short = "| shortname alias = Italia\n" if code == "ITA" else ""
                data.append((i + 10, canonical, f"{{{{Example\n| alias = {target}\n{short}}}}}", None, "10"))
            write_wikipedia(templates, data)

            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--complete-wiki", "--index", index, "--output", output,
                                    wikipedia, templates))
            flag = json.loads((output / "json/enwiki-100-1.json").read_text())
            self.assertEqual([row[0] for row in flag["text"][1:]], ["GBR", "FR", "Italia"])
            self.assertEqual([row[0] for row in flag["entity"][1:]], ["Q1", "Q2", "Q3"])
            person = json.loads((output / "json/enwiki-100-2.json").read_text())
            self.assertEqual([row[0] for row in person["entity"][1:]], ["Q4", "Q5", "Q6", "", "Q5"])
            self.assertEqual(person["text"][-2][0], "Katherine Johnson")

            artifacts = root / "extracted"
            self.assert_success(script("mammotab_extract.py", wikipedia, "--country-data-dump", templates,
                                       "--output", artifacts))
            with gzip.open(artifacts / wikipedia.name / "diz_100.json.gz", "rt", encoding="utf-8") as reader:
                staged = json.load(reader)["tables"]
            self.assertEqual(staged["enwiki-100-1"]["link"], flag["link"])
            self.assertEqual(staged["enwiki-100-2"]["link"], person["link"])

    def test_flag_icons_recover_matching_country_names_in_geographic_columns(self):
        source = """{| class="wikitable"
! rowspan="2" | Headquarters<ref>Source</ref> !! colspan="2" | Team affiliation
|-
! Federation !! Person
|-
| {{flagicon|FRA}} France || {{flagicon|FRA}} France || [[Ada Lovelace]]
|-
| {{flag icon|ITA}} Italia || {{flagicon|ITA}} Italy || [[Grace Hopper]]
|-
| {{flag_icon|ITA|variant}} Italia || {{flagicon|FRA}} || [[Alan Turing]]
|-
| {{flagicon|ITA}} France || {{flagicon|ITA}} [[Italy]] || [[Katherine Johnson]]
|-
| {{flagicon|ITA}} [[Italy]] || {{flagicon|ITA}} Italy || [[Edsger Dijkstra]]
|-
| {{flagicon|FRA}} || {{flagicon|FRA}} France || [[Barbara Liskov]]
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            titles = ("France", "Italy", "Ada Lovelace", "Grace Hopper", "Alan Turing",
                      "Katherine Johnson", "Edsger Dijkstra", "Barbara Liskov")
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(titles, 1)])
            write_wikipedia(wikipedia, [(100, "Works", source, None)] + [
                (i, title, "", None) for i, title in enumerate(titles, 1)
            ] + [
                (200, "Template:Country data FRA", "", "Template:Country data France", "10"),
                (201, "Template:Country data ITA", "", "Template:Country data Italy", "10"),
                (210, "Template:Country data France", "{{Example\n| alias = France\n}}", None, "10"),
                (211, "Template:Country data Italy", "{{Example\n| alias = Italy\n| shortname alias = Italia\n}}", None, "10"),
            ])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia))

            table = json.loads((output / "json/enwiki-100-1.json").read_text())
            self.assertEqual([row[0] for row in table["text"][2:]], ["France", "Italia", "Italia", "France", "Italy", ""])
            self.assertEqual([row[0] for row in table["entity"][2:]], ["Q1", "Q2", "", "", "Q2", ""])
            self.assertEqual([row[1] for row in table["entity"][2:]], ["", "", "", "Q2", "", ""])

    def test_row_headers_and_citation_links_do_not_hide_cea_cells(self):
        source = """{| class="wikitable"
! scope="col" | Place !! scope="col" | Population
|-
! scope="row" | [[Alpha]]<ref name="quote">See [[Citation]].</ref>
| 10
|-
! scope="row" | [[Beta]]{{efn|{{small|See [[Citation]].}}}}
|
|-
! scope="row" | [[Gamma]]<ref name="quote" />
| 30
|-
! scope="row" | [[Delta]]
|
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "enwiki.xml"
            titles = ("Alpha", "Beta", "Gamma", "Delta")
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": title}) for i, title in enumerate(titles, 1)])
            write_wikipedia(wikipedia, [(100, "Places", source, None)])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--index", index, "--output", output, wikipedia))

            data = json.loads((output / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual(data["header"], [["Place", "Population"]])
            self.assertEqual([row[0] for row in data["text"][1:]], list(titles))
            self.assertEqual(read_csv(output / "gt" / "CEA_mammotab_gt.csv"), [
                ["enwiki-100-1", str(i - 1), "0", f"http://www.wikidata.org/entity/Q{i}"] for i in range(1, 5)
            ])

    def test_partial_italian_dump_keeps_missing_titles_unresolved_and_sums_all_tables(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "itwiki.xml"
            write_snapshot(snapshot, [
                item("Q1", {"itwiki": "Alpha"}, aliases={"it": ["Alfa"]}),
                item("Q2", {"itwiki": "Beta"}),
                item("Q10", {"itwiki": "Exampleland"}),
                item("Q11", {"itwiki": "Otherland"}),
                item("Q99", {"enwiki": "Alpha"}),
            ])
            write_wikipedia(wikipedia, [(100, "Località A", TABLE, None), (101, "Località B", TABLE, None)],
                            wiki="itwiki")
            self.assert_success(cli("index", snapshot, index, "--wiki", "enwiki", "--wiki", "itwiki"))
            output = root / "dataset"
            self.assert_success(cli("run", "--wiki", "itwiki", "--index", index, "--output", output,
                                    "--augment", "aliases=100", wikipedia))
            self.assertEqual(len(list((output / "json").glob("*.json"))), 2)
            table = json.loads((output / "json" / "itwiki-100-1.json").read_text())
            self.assertNotIn("column_evidence_policy", json.loads((output / "manifest.json").read_text()))
            self.assertEqual(table["text"][1][0], "Alfa")
            self.assertEqual(table["entity"][1][0], "Q1")
            self.assertEqual(table["link_status"][4][0], "unresolved")
            stats = json.loads((output / "mammostats_semtab.json").read_text())
            self.assertEqual([stats[key] for key in ("n_tables", "rows", "cols", "nils", "all_entities")],
                             [2, 12, 4, 0, 4])

    def test_rejects_mixed_wikipedia_editions_before_publishing_a_dataset(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index = root / "items.bz2", root / "items.sqlite"
            english, italian, output = root / "01.xml", root / "02.xml", root / "dataset"
            write_snapshot(snapshot, [item("Q1", {"enwiki": "Alpha", "itwiki": "Alfa"})])
            self.assert_success(cli("index", snapshot, index, "--wiki", "enwiki", "--wiki", "itwiki"))
            write_wikipedia(english, [(100, "Alpha", "", None)], wiki="enwiki")
            write_wikipedia(italian, [(101, "Alfa", "", None)], wiki="itwiki")

            result = cli("run", "--wiki", "enwiki", "--complete-wiki", "--index", index,
                         "--output", output, english, italian)

            self.assertNotEqual(result.returncode, 0, result.stdout)
            self.assertIn(f"{italian}: dump belongs to itwiki, expected enwiki", result.stderr)
            self.assertFalse(output.exists())

    def test_invalid_redirects_stay_unknown_with_stale_wikidata_matches(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            place_type = {"P31": [statement("Q20")]}
            write_snapshot(snapshot, [
                item("Q1", {"enwiki": "Alpha"}, place_type), item("Q2", {"enwiki": "Beta"}, place_type),
                item("Q3", {"enwiki": "Gamma"}, place_type), item("Q10", {"enwiki": "Exampleland"}),
                item("Q11", {"enwiki": "Otherland"}), item("Q20"),
                item("Q97", {"enwiki": "Ghost"}), item("Q98", {"enwiki": "Loop A"}),
                item("Q99", claims=place_type, labels={"en": "Ghost"}),
            ])
            table = TABLE.replace("[[Missing]]", "[[Broken redirect]]").replace("Page without an item", "Loop A")
            write_wikipedia(wikipedia, [
                (100, "Places", table, None), (1, "Alpha", "", None), (2, "Beta", "", None),
                (3, "Gamma", "", None), (4, "Old Gamma", "", "Gamma"),
                (5, "Broken redirect", "", "Ghost"), (6, "Loop A", "", "Loop B"),
                (7, "Loop B", "", "Loop A"),
                (10, "Exampleland", "", None), (11, "Otherland", "", None),
            ])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--index", index, "--output", output, "--complete-wiki", wikipedia))

            data = json.loads((output / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([data["entity"][row][0] for row in (3, 4, 5)], ["Q3", "", ""])
            self.assertEqual([data["link_status"][row][0] for row in (3, 4, 5)],
                             ["redirect", "unresolved", "unresolved"])
            self.assertEqual(data["stats"]["nils"], 0)

            partial = root / "partial"
            self.assert_success(cli("run", "--index", index, "--output", partial, wikipedia))
            data = json.loads((partial / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual([data["entity"][row][0] for row in (4, 5)], ["Q97", ""])

    def test_conflicting_titles_and_redirects_to_them_stay_unknown(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index = root / "items.bz2", root / "items.sqlite"
            first, second = root / "01.xml", root / "02.xml"
            write_snapshot(snapshot, [item(qid, {"enwiki": title}) for qid, title in (
                ("Q1", "Alpha"), ("Q2", "Beta"), ("Q3", "Gamma"), ("Q4", "Shared"),
                ("Q10", "Exampleland"), ("Q11", "Otherland"),
            )])
            source = TABLE.replace("[[Missing]]", "[[Shared]]").replace("[[Page without an item]]", "[[Alias]]")
            write_wikipedia(first, [
                (100, "Places", source, None), (1, "Alpha", "", None), (2, "Beta", "", None),
                (3, "Gamma", "", None), (5, "Old Gamma", "", "Gamma"), (6, "Shared", "", None),
                (7, "Alias", "", "Shared"), (10, "Exampleland", "", None), (11, "Otherland", "", None),
            ])
            write_wikipedia(second, [(8, "Shared", "", "Alpha"), (10, "Exampleland", "", None)])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--index", index, "--output", output,
                                    "--complete-wiki", first, second))

            data = json.loads((output / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual(data["link_status"][4:6], [["unresolved", "title"], ["unresolved", "title"]])
            self.assertEqual(data["entity"][4:6], [["", "Q11"], ["", "Q10"]])
            self.assertEqual(data["stats"]["nils"], 0)

    def test_empty_export_produces_valid_files_and_zero_statistics(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, [item("Q1", {"enwiki": "Alpha"})])
            write_wikipedia(wikipedia, [(100, "Alpha", "An article without tables.", None)])
            self.assert_success(cli("index", snapshot, index))
            output = root / "dataset"
            self.assert_success(cli("run", "--index", index, "--output", output, wikipedia))
            self.assertEqual(read_csv(output / "target" / "CEA_mammotab_target.csv"), [])
            summary = json.loads((output / "mammostats_semtab.json").read_text())
            self.assertEqual([summary[key] for key in ("n_tables", "min_rows", "max_cols", "all_entities")],
                             [0, 0, 0, 0])

    def test_text_transformations_update_export_and_preserve_entity_annotations(self):
        source = """{| class="wikitable"
! Organisation !! Quantity
|-
| [[Alpha|United Arab Emirates dirham]] || 10
|-
| [[Beta]] || 20
|-
| [[Gamma]] || 30
|}
"""
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, [item("Q1", {"enwiki": "Alpha"}), item("Q2", {"enwiki": "Beta"}),
                                      item("Q3", {"enwiki": "Gamma"})])
            write_wikipedia(wikipedia, [(100, "Organisations", source, None)])
            self.assert_success(cli("index", snapshot, index))
            acro = root / "acronyms"
            self.assert_success(cli("run", "--index", index, "--output", acro,
                                    "--augment", "acronyms=100", wikipedia))
            acro_file = acro / "json" / "enwiki-100-1.json"
            data = json.loads(acro_file.read_text())
            self.assertEqual(data["text"][1], ["AED", "10"])
            self.assertEqual(data["stats"]["acro_added"], 1)

            altered = root / "altered"
            self.assert_success(cli("run", "--index", index, "--output", altered,
                                    "--augment", "typos=100", "--augment", "numbers=100", wikipedia))
            changed = json.loads((altered / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual(changed["entity"], data["entity"])
            self.assertEqual([changed["stats"][key] for key in ("typos_added", "approx_added")], [3, 3])
            self.assertNotEqual(changed["text"][2][0], "Beta")
            self.assertEqual(abs(float(changed["text"][2][1]) - 20), 1)
            self.assertEqual(read_csv(altered / "tables" / "enwiki-100-1.csv")[2], changed["text"][2])

    def test_standalone_stages_export_the_same_annotations(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, [
                item("Q1", {"enwiki": "Alpha"}, {"P17": [statement("Q10")]}),
                item("Q2", {"enwiki": "Beta"}, {"P17": [statement("Q11")]}),
                item("Q3", {"enwiki": "Gamma"}, {"P17": [statement("Q10")]}),
                item("Q10", {"enwiki": "Exampleland"}), item("Q11", {"enwiki": "Otherland"}),
            ])
            write_wikipedia(wikipedia, [
                (100, "Places", TABLE, None), (200, "Old Gamma", "", "Gamma"),
                (1, "Alpha", "", None), (2, "Beta", "", None), (3, "Gamma", "", None),
                (10, "Exampleland", "", None), (11, "Otherland", "", None),
            ])
            self.assert_success(cli("index", snapshot, index))
            combined = root / "combined"
            self.assert_success(cli("run", "--index", index, "--output", combined,
                                    "--complete-wiki", wikipedia))
            self.assert_success(script("mammotab_v3.py", wikipedia, "--output", "extracted", cwd=root))
            self.assert_success(script("mammotab_filter.py", "extracted", wikipedia.name, "filtered", cwd=root))
            filtered, = (root / "filtered" / wikipedia.name).glob("diz_*.json.gz")
            with gzip.open(filtered, "rt", encoding="utf-8") as source:
                page = json.load(source)
            table, = page["tables"].values()
            table["header"][0].append("Wikidata ID")
            for row, (text, links) in enumerate(zip(table["text"], table["link"])):
                text.append(f"Q{row}" if row else "Wikidata ID")
                links.append(f":d:Q{row}" if row else "")
            with gzip.open(filtered, "wt", encoding="utf-8") as target:
                json.dump(page, target)
            self.assert_success(script("mammotab_wikidata.py", "filtered", wikipedia.name, "annotated",
                                       "--index", index, "--wikipedia-dump", wikipedia, "--complete-wiki", cwd=root))
            self.assert_success(script("mammotab_semtab.py", "annotated", "stages", "--index", index, cwd=root))
            self.assert_success(script("mammotab_cpa.py", "annotated", "--index", index, cwd=root))
            self.assert_success(script("mammostats.py", "annotated", cwd=root))
            for name in ("CEA", "CTA", "CPA"):
                artifact = f"gt/{name}_mammotab_gt.csv"
                self.assertEqual(read_csv(combined / artifact), read_csv(root / "stages" / artifact))
            self.assertEqual(read_csv(root / "cpa_gt.csv"), [["enwiki-100-1", "0", "1", "P17"]])
            self.assertEqual(json.loads((root / "mammostats.json").read_text())["n_tables"], 1)

    def test_disambiguation_keeps_the_first_four_examples_from_the_same_column(self):
        from unittest.mock import patch

        from utilities.dataset_pipeline import run_pipeline
        from utilities.extraction import ExtractionOptions

        names = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon")
        page_title = "Named places"
        source = """{| class="wikitable"
|+ Named places
! Place !! Country
|-
| [[Alpha]] || [[Exampleland]]
|-
| [[Beta]] || [[Otherland]]
|-
| [[Mercury]] || [[Exampleland]]
|-
| [[Gamma]] || [[Otherland]]
|-
| [[Delta]] || [[Exampleland]]
|-
| [[Epsilon]] || [[Otherland]]
|}
"""
        places = {"P31": [statement("Q20")]}
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wiki = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, [
                *(item(f"Q{i}", {"enwiki": name}, places) for i, name in enumerate(names, 1)),
                item("Q10", {"enwiki": "Exampleland"}), item("Q11", {"enwiki": "Otherland"}), item("Q20"),
                item("Q40", claims=places, labels={"en": "Mercury"}, descriptions={"en": "planet"}),
                item("Q41", claims=places, labels={"en": "Mercury"}, descriptions={"en": "one of the named places"}),
            ])
            write_wikipedia(wiki, [
                (100, page_title, source, None), (120, "Mercury", "", None),
                *((i, name, "", None) for i, name in enumerate(names, 1)),
                (10, "Exampleland", "", None), (11, "Otherland", "", None),
            ])
            self.assert_success(cli("index", snapshot, index))
            destination = root / "dataset"
            with patch("utilities.disambiguation.LocalDisambiguator") as create_model:
                model = create_model.return_value.__enter__.return_value
                model.MAX_CANDIDATES = 12
                model.choose.return_value = "Q41"
                run_pipeline([wiki], index, destination, "enwiki", True, ExtractionOptions(), {}, 0,
                             llm_model="mock.gguf")
                model.choose.assert_called_once_with(
                    ("Q40", "Q41"), "Mercury", "Place", page_title,
                    ["Alpha (Q1)", "Beta (Q2)", "Gamma (Q3)", "Delta (Q4)"],
                )
            table = json.loads((destination / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual((table["entity"][3][0], table["link_status"][3][0]), ("Q41", "llm"))
            self.assertEqual(table["stats"]["llm_attempts"], 1)
            self.assertEqual(table["stats"]["llm_links"], 1)

            deterministic = root / "rules"
            self.assert_success(cli("run", "--index", index, "--output", deterministic, "--complete-wiki", wiki))
            rules = json.loads((deterministic / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual(rules["link_status"][3][0], "column_evidence")
            for key in ("entity", "types", "col_type_perfect"):
                self.assertEqual(rules[key], table[key])
            manifest = json.loads((deterministic / "manifest.json").read_text())
            self.assertIsNone(manifest["llm_model"])
            self.assertNotIn("llm_policy", manifest)
            self.assertEqual(manifest["column_evidence_policy"], "column-evidence-v2")
            for stats in (rules["stats"], json.loads((deterministic / "mammostats_semtab.json").read_text())):
                self.assertEqual((stats["column_evidence_attempts"], stats["column_evidence_links"]), (1, 1))
                self.assertEqual((stats["llm_attempts"], stats["llm_links"]), (0, 0))
            for task in ("CEA", "CTA", "CPA"):
                path = f"gt/{task}_mammotab_gt.csv"
                self.assertEqual((deterministic / path).read_bytes(), (destination / path).read_bytes())

            disabled = root / "baseline"
            args = ("run", "--index", index, "--output", disabled, "--complete-wiki", "--no-proposals")
            self.assertNotEqual(cli(*args, "--llm-model", "mock.gguf", wiki).returncode, 0)
            self.assert_success(cli(*args, wiki))
            baseline = json.loads((disabled / "json" / "enwiki-100-1.json").read_text())
            self.assertEqual((baseline["entity"][3][0], baseline["link_status"][3][0]), ("", "unresolved"))
            self.assertNotIn("column_evidence_policy", json.loads((disabled / "manifest.json").read_text()))

    @unittest.skipUnless(os.environ.get("MAMMOTAB_TEST_MODEL"), "set MAMMOTAB_TEST_MODEL to a local GGUF")
    def test_local_model_only_receives_unresolved_wikidata_candidates(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, [
                item("Q1", {"enwiki": "Alpha"}, {"P31": [statement("Q20")]}),
                item("Q2", {"enwiki": "Beta"}, {"P31": [statement("Q20")]}),
                item("Q3", {"enwiki": "Old Gamma"}, {"P31": [statement("Q20")]}),
                item("Q10", {"enwiki": "Exampleland"}), item("Q11", {"enwiki": "Otherland"}),
                item("Q20"),
                item("Q40", claims={"P31": [statement("Q20")]}, labels={"en": "Mercury"},
                     descriptions={"en": "the smallest planet in the Solar System"}),
                item("Q41", claims={"P31": [statement("Q20")]}, labels={"en": "Mercury"},
                     descriptions={"en": "a messenger deity in ancient Roman mythology"}),
            ])
            astronomical_table = TABLE.replace('! Repeated !! Place !! Country',
                                               '|+ Rocky planets in the Solar System\n! Repeated !! Planet !! Country')
            astronomical_table = astronomical_table.replace("Page without an item", "Mercury")
            write_wikipedia(wikipedia, [
                (100, "Planets", astronomical_table, None), (120, "Mercury", "", None),
                (1, "Alpha", "", None), (2, "Beta", "", None), (3, "Old Gamma", "", None),
                (10, "Exampleland", "", None), (11, "Otherland", "", None),
            ])
            result = cli("index", snapshot, index)
            self.assertEqual(result.returncode, 0, result.stderr)
            destination = root / "dataset"
            result = cli("run", "--index", index, "--output", destination, "--complete-wiki",
                         "--llm-model", os.environ["MAMMOTAB_TEST_MODEL"], wikipedia)
            self.assertEqual(result.returncode, 0, result.stderr)
            table, = (destination / "json").glob("*.json")
            data = json.loads(table.read_text())
            self.assertEqual(data["entity"][1][0], "Q1")
            self.assertEqual(data["entity"][4][0], "NIL")
            self.assertIn(data["entity"][5][0], ("", "Q40", "Q41"))
            self.assertEqual(data["stats"]["llm_attempts"], 1)
            self.assertEqual(data["stats"]["llm_links"], int(bool(data["entity"][5][0])))


if __name__ == "__main__":
    unittest.main()
