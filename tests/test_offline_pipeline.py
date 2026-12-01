import csv
import gzip
import json
import os
from pathlib import Path
import tempfile
import unittest
import xml.etree.ElementTree as ET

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
    for (number, title, text, redirect) in pages:
        page = ET.SubElement(root, "page")
        for field, value in [("title", title), ("ns", "0"), ("id", str(number))]:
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
                item("Q20"), item("Q21"),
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
            write_wikipedia(wikipedia, [(100, "Places", TABLE, None), (200, "Old Gamma", "", "Gamma")])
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
            write_wikipedia(wikipedia, [(100, "Planets", astronomical_table, None), (120, "Mercury", "", None)])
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
