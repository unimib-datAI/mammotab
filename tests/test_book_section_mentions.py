import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.book_section_mentions import BOOK_SECTION_STATUS, book_section_item


class BookSectionMentionsTests(unittest.TestCase):
    def test_requires_matching_title_and_unique_same_series_work(self):
        types = {"Q1": ("Q277759",), "Q2": ("Q7725634",), "Q3": ("Q7725634",), "Q4": ("Q11424",)}
        claims = {"Q2": ("Q1",), "Q3": ("Q1",), "Q4": ("Q1",)}

        def find(visible, anchor, candidates, *, role="Book", series="Q1"):
            return book_section_item(
                role, visible, anchor, candidates, series=lambda: series,
                types=lambda item: types.get(item, ()), part_of_series=lambda item: claims.get(item, ()),
            )

        self.assertEqual(find("Dark Tide I: Onslaught", "Dark Tide I: Onslaught", [("Q2", {"Dark Tide: Onslaught"})]), "Q2")
        self.assertEqual(find("Hero’s Trial", "Hero's Trial", [("Q2", {"Hero's Trial"})]), "Q2")
        self.assertEqual(find("Dark Tide II: Onslaught", "Dark Tide I: Onslaught", [("Q2", {"Dark Tide: Onslaught"})]), "")
        self.assertEqual(find("Dark Tide I: Onslaught", "Dark Tide I: Onslaught", [("Q2", {"Dark Tide II: Onslaught"})]), "")
        self.assertEqual(find("Dark Tide IV: Onslaught", "Dark Tide IV: Onslaught", [("Q2", {"Dark Tide: Onslaught"})]), "")
        self.assertEqual(find("Hero's Trial", "Hero's Trial", [("Q2", {"Hero's Trial"})], role="Author"), "")
        self.assertEqual(find("Hero's Trial", "Hero's Trial", [("Q2", {"Hero's Trial"})], series="Q99"), "")
        self.assertEqual(find("Hero's Trial", "Hero's Trial", []), "")
        self.assertEqual(find("Hero's Trial", "Hero's Trial", [("Q4", {"Hero's Trial"})]), "")
        self.assertEqual(find("Hero's Trial", "Hero's Trial", [("Q2", {"Hero's Trial"}), ("Q3", {"Hero's Trial"})]), "")

    def test_pipeline_preserves_exact_local_section_and_raw_labels(self):
        raw = """{| class="wikitable"
! Book !! Author
|-
| [[#Vector Prime|Vector Prime]] || [[First Author]]
|-
| [[#Dark Tide I: Onslaught|Dark Tide I: Onslaught]] || [[Second Author]]
|-
| [[#Hero's Trial|Hero’s Trial]] || [[Third Author]]
|}
===''Vector Prime''===
===''Dark Tide I: Onslaught''===
===''Hero's Trial''===
"""
        books = ("Vector Prime", "Dark Tide: Onslaught", "Hero's Trial")
        sections = ("Vector Prime", "Dark Tide I: Onslaught", "Hero's Trial")
        authors = ("First Author", "Second Author", "Third Author")
        entries = [
            item("Q1", {"enwiki": "Example book series"}, {"P31": [statement("Q277759")]}),
            item("Q7725634"),
            item("Q5"),
            *(item(f"Q{i}", {"enwiki": book},
                   {"P31": [statement("Q7725634")], "P179": [statement("Q1")], "P50": [statement(f"Q{i+10}")]})
              for i, book in enumerate(books, 2)),
            *(item(f"Q{i}", {"enwiki": author}, {"P31": [statement("Q5")]}) for i, author in enumerate(authors, 12)),
        ]
        pages = [(100, "Example book series", raw, None)]
        pages += [(i, author, "", None) for i, author in enumerate(authors, 12)]
        for i, (book, section) in enumerate(zip(books, sections), 2):
            target = f"Example book series#{section}"
            pages.append((i, book, f"#REDIRECT [[{target}]]", target))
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
            table_id = "enwiki-100-1"
            table = json.loads((output / "json" / f"{table_id}.json").read_text())
            self.assertEqual([row[0] for row in table["entity"][1:]], ["Q2", "Q3", "Q4"])
            self.assertEqual([row[0] for row in table["link_status"][1:]],
                             ["section", BOOK_SECTION_STATUS, BOOK_SECTION_STATUS])
            self.assertEqual(table["text"][3][0], "Hero’s Trial")
            self.assertEqual(table["link"][3][0], "#Hero's_Trial")
            self.assertEqual(table["col_type_perfect"], ["Q7725634", "Q5"])
            self.assertIn([table_id, "0", "1", "P50"], read_csv(output / "gt" / "CPA_mammotab_gt.csv"))
            self.assertEqual(table["stats"]["nils"], 0)


if __name__ == "__main__":
    unittest.main()
