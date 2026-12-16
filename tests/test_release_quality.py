import unittest

from utilities.release_quality import ReleaseQuality, check_conflicts, exclusion_reason


def table(values):
    rows = [["Q99", "Q98"], *values]
    return {"header": [["Year", "Country"]], "entity": rows, "text": [["a", "b"] for _ in rows],
            "link": [["", "Example_article"] for _ in rows]}


class QualityGateTests(unittest.TestCase):
    def test_header_nil_and_missing_values_never_complete_a_column(self):
        sample = table([["Q1", "Q3"], ["Q2", "NIL"], ["", "Q42"]])
        self.assertEqual(exclusion_reason(sample), "too_few_items")
        self.assertIsNone(exclusion_reason(sample, 2))
        self.assertEqual(exclusion_reason(table([["", "NIL"]] * 3)), "no_items")
        self.assertEqual(exclusion_reason(table([["Q0", "Qbad"]] * 3)), "no_items")

    def test_keep_nil_in_a_table_supported_by_other_evidence(self):
        valid = table([["Q1", "NIL"], ["Q2", ""], ["Q2", ""]])
        gate = ReleaseQuality(3, [])
        self.assertEqual(list(gate.select([("good", valid), ("bad", table([["", "NIL"]]))])),
                         [("good", valid)])
        self.assertEqual(valid["entity"][1][1], "NIL")
        self.assertEqual(gate.summary()["excluded_after_annotation"], {"no_items": 1})
        self.assertEqual(gate.summary()["kept"], 1)

    def test_unresolved_title_in_nil_aborts_export(self):
        sample = table([["Q1", "NIL"]] * 3)
        check_conflicts(sample, {"Other"})
        with self.assertRaisesRegex(ValueError, "snapshot conflict"):
            check_conflicts(sample, {"Example article"})

    def test_headers_body_and_captions_are_screened(self):
        for i in [0, 3]:
            sample = table([["Q1", "Q2"]] * 3)
            sample["text"][i][1] = "PHI}}"
            self.assertEqual(exclusion_reason(sample), "markup")
        sample = table([["Q1", "Q2"]] * 3)
        sample["caption"] = "[[bad"
        self.assertEqual(exclusion_reason(sample), "markup")

    def test_invalid_cutoff_and_misaligned_rows_rejected(self):
        with self.assertRaises(ValueError):
            exclusion_reason(table([]), 0)
        with self.assertRaises(ValueError):
            exclusion_reason(table([["Q1", "Q2"], ["Q3"]]))

    def test_stray_table_attributes_are_not_data(self):
        sample = table([["Q1", "Q2"]] * 3)
        for value in ("colspan=2", "ROWSPAN = 3", "Other !width = 10%|Location",
                      "data-sort-value=1", "{|\n|-\n|nested\n|}"):
            sample["text"][1][1] = value
            self.assertEqual(exclusion_reason(sample), "layout")
        for value in ("x = y", "Class A", "wingspan=4", "A | B"):
            sample["text"][1][1] = value
            self.assertIsNone(exclusion_reason(sample))
        sample["caption"] = "style=text-align:center;"
        self.assertEqual(exclusion_reason(sample), "layout")

    def test_quality_profile_end_to_end(self):
        import json
        from pathlib import Path
        import tempfile
        from zipfile import ZipFile
        from test_offline_pipeline import write_wikipedia
        from test_offline_index import write_snapshot, item, cli

        def markup(names):
            return '{| class="wikitable"\n! Name !! Title\n' + ''.join(
                f'|-\n| [[{name}]] || [[{title}]]\n'
                for name, title in zip(names, ["Sunmi", "Future page", "Future link"])
            ) + '|}\n'

        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            snapshot, index, wiki = path / "items.bz2", path / "items.sqlite", path / "wiki.xml"
            names = ["Alpha", "Beta", "Gamma"]
            write_snapshot(snapshot, [item(f"Q{i}", {"enwiki": n}) for i, n in enumerate(names, 1)])
            pages = [(i, n, "", None) for i, n in enumerate(names, 1)]
            pages.extend([(100, "Eligible", markup(names), None),
                          (101, "Too few", markup(["Alpha", "Beta", "No third item"]), None),
                          (102, "None", markup(["Absent A", "Absent B", "Absent C"]), None)])
            write_wikipedia(wiki, pages, wiki="enwiki")
            result = cli("index", snapshot, index)
            self.assertEqual(result.returncode, 0, result.stderr)
            archive = path / "export.zip"
            result = cli("run", "--complete-wiki", "--index", index, "--output", archive, "--zip",
                         "--quality-en-2026", wiki)
            self.assertEqual(result.returncode, 0, result.stderr)
            with ZipFile(archive) as z:
                quality = json.loads(z.read("manifest.json"))["quality"]
                self.assertEqual(quality["kept"], 1)
                self.assertEqual(quality["excluded_after_annotation"], {"no_items": 1, "too_few_items": 1})
                data = json.loads(z.read("json/enwiki-100-1.json"))
                self.assertEqual([r[1] for r in data["entity"][1:]], ["", "NIL", "NIL"])
                self.assertEqual(data["link_status"][1][1], "unresolved")
                self.assertNotIn(b"enwiki-101-", z.read("gt/CEA_mammotab_gt.csv"))

            # Never force an old abstention if a different snapshot contains the article.
            write_wikipedia(wiki, [*pages, (103, "Sunmi", "", None)], wiki="enwiki")
            rejected = path / "inconsistent.zip"
            result = cli("run", "--complete-wiki", "--index", index, "--output", rejected, "--zip",
                         "--quality-en-2026", wiki)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("no longer absent", result.stderr)
            self.assertFalse(rejected.exists())

    def test_quality_profile_rejects_incompatible_input(self):
        from utilities.dataset_pipeline import run_pipeline
        from utilities.extraction import ExtractionOptions
        from pathlib import Path
        import tempfile

        with tempfile.TemporaryDirectory() as temp:
            for wiki, complete, filtered, augment in (
                ("itwiki", True, None, {}), ("enwiki", False, None, {}),
                ("enwiki", True, [], {}), ("enwiki", True, None, {"some": 1}),
            ):
                with self.assertRaisesRegex(ValueError, "complete unaugmented"):
                    run_pipeline([], "unused", Path(temp) / "output", wiki, complete, ExtractionOptions(),
                                 augment, 0, filtered_tables=filtered, quality_en_2026=True)
