from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from utilities import title_conflicts as conflicts
from utilities.wikidata_annotations import TableAnnotator
from utilities.wikimedia_snapshots import read_title_conflicts


class Catalog:
    complete = True

    def resolve(self, title):
        if title == "Broken redirect":
            return None, False
        return title, title == "Existing"


def source_table(*cells):
    rows = (("unresolved", "Ignored_header", ""), *cells)
    return {
        "source": {"wiki": "enwiki"},
        "header": [["Heading"]],
        "link_status": [[status] for status, _, _ in rows],
        "link": [[link] for _, link, _ in rows],
        "entity": [[item] for _, _, item in rows],
    }


class TitleConflictTests(unittest.TestCase):
    def test_pinned_lists_are_disjoint_normalized_and_compatible_with_pipeline(self):
        archived = conflicts.load_title_conflicts()
        all_titles = conflicts.load_title_conflicts(include_additional=True)
        additional, metadata = read_title_conflicts(conflicts.ADDITIONAL_TITLE_CONFLICTS)
        self.assertIsInstance(archived, frozenset)
        self.assertEqual(archived, read_title_conflicts(conflicts.DEFAULT_TITLE_CONFLICTS)[0])
        self.assertEqual(len(archived), 749)
        self.assertEqual(len(additional), 1434)
        self.assertFalse(archived & additional)
        self.assertEqual(metadata["sha256"], conflicts.ADDITIONAL_SHA256)
        self.assertEqual(all_titles, archived | additional)
        self.assertEqual(len(all_titles), 2183)
        self.assertIn("Q12 (New York City bus)", archived)
        self.assertIn("Coastal rowing at the 2026 Summer Youth Olympics – Men's solo", additional)
        canonical = "".join(f"{key}\n" for key in sorted(all_titles)).encode()
        self.assertEqual(sha256(canonical).hexdigest(),
                         "71424dd5b0359f711c97183cce2c19acbfd4dac56aee0cbcb1d66a53f295691e")

    def test_bad_format_and_digest_fail_closed(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "titles.txt"
            for content in ("", "A\nA\n", "B\nA\n", "A_B\n", "A\r\n", "A", "A\n\n",
                            "A\tQ12\n", "Q1234\n", "A\u200e\n", "{{A}}\n", "Talk:A\n"):
                with self.subTest(content=content), self.assertRaisesRegex(ValueError, "normalized"):
                    path.write_bytes(content.encode())
                    conflicts.load_title_conflicts(path)
            path.write_bytes(b"Changed\n")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                conflicts.load_title_conflicts(path)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                conflicts.verify_observed_conflicts(path, Catalog())

    def test_reconstruct_only_plain_unresolved_body_links(self):
        table = source_table(
            ("unresolved", "absent_title#Section", ""), ("unresolved", "Absent%20title", ""),
            ("unresolved", "Cafe\u0301", ""), ("unresolved", "Existing", ""),
            ("unresolved", "Broken_redirect", ""), ("unresolved", "", ""),
            ("unresolved", "Talk:Absent", ""), ("unresolved", "{{position|CB}}", ""),
            ("unresolved", "Masked<!--note-->", ""), ("unresolved", "Text\u200e", ""),
            ("unresolved", "Q123", ""), ("title", "Assigned", "Q4321"),
            ("nil", "Missing", "NIL"), ("unlinked", "", ""))
        counts = conflicts.observed_title_counts([table], Catalog())
        self.assertEqual(counts, {"Absent title": 2, "Café": 1})

    def test_inconsistent_status_edition_or_catalog_rejected(self):
        with self.assertRaisesRegex(ValueError, "assigned item"):
            conflicts.observed_title_counts([source_table(("unresolved", "A", "Q2"))], Catalog())
        wrong_wiki = source_table()
        wrong_wiki["source"]["wiki"] = "itwiki"
        with self.assertRaisesRegex(ValueError, "enwiki"):
            conflicts.observed_title_counts([wrong_wiki], Catalog())
        partial = Catalog()
        partial.complete = False
        with self.assertRaisesRegex(ValueError, "complete"):
            conflicts.load_title_conflicts(catalog=partial)
        present = Mock(complete=True)
        present.resolve.side_effect = lambda title: (title, True)
        with self.assertRaisesRegex(ValueError, "no longer absent"):
            conflicts.load_title_conflicts(catalog=present)

    def test_title_conflicts_suppress_nil_without_supplying_entities(self):
        index = Mock()
        index.title.return_value = ("Q42",)
        model = TableAnnotator(index, "enwiki", Catalog(),
                               wikipedia_title_conflicts=conflicts.load_title_conflicts())
        self.assertEqual(model._find_matches("Hotel_Babylon_(BBC_series)#Cast"), ((), "unresolved"))
        self.assertEqual(model._find_matches("Other_missing_title"), ((), "nil"))
        index.title.assert_not_called()
        self.assertEqual(model._find_matches("Existing"), (("Q42",), "title"))

    def test_archive_reconstruction_checks_frequency_as_well_as_membership(self):
        with TemporaryDirectory() as folder:
            path = Path(folder) / "evidence.zip"
            with ZipFile(path, "w") as archive:
                archive.writestr("json/enwiki-123-1.json",
                                 json.dumps(source_table(("unresolved", "Absent", ""))))
                archive.writestr("gt/CEA.csv", "enwiki-123-1,0,0,Q123\n")
            with patch.object(conflicts, "AUDITED_SHA256", sha256(path.read_bytes()).hexdigest()), \
                    patch.object(conflicts, "load_title_conflicts", return_value=frozenset({"Absent"})):
                with self.assertRaisesRegex(ValueError, "frequencies"):
                    conflicts.verify_observed_conflicts(path, Catalog())
                with patch.object(conflicts, "_COUNTS_SHA256", sha256(b"Absent\t1\n").hexdigest()):
                    self.assertEqual(conflicts.verify_observed_conflicts(path, Catalog()), {"Absent": 1})
