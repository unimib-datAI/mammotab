"""Regression cases for loss of source roles in the English export."""

from types import SimpleNamespace
import unittest

import wikitextparser as wtp

from utilities.extraction import ExtractionOptions, Tokenizer, _extract_cells, extract_tables
from utilities.section_headers import apply_plan, section_plan
from utilities.tables import MATRICES, body, filter_table, project_table


def extract(markup, wiki="enwiki"):
    page = SimpleNamespace(namespace="0", id=1, redirect=False, text=markup)
    (_, table), = extract_tables(page, wiki, ExtractionOptions())
    return table


YEAR = """{| class="wikitable"
! Date !! Place
|-
! colspan="2" | 2004
|-
| 17 November || [[Barcelona]]
|-
! colspan="2" | [[2005 season|2005]]
|-
| 9 February || [[Birmingham]]
|-
| 26 March || [[Bucharest]]
|}"""


PARTY = """{| class="wikitable"
! Member !! colspan=2 | Party !! Constituency !! Date !! Age
|-
| [[Alice]] || {{Party name with color|Alpha}} || North || 1 May 1991 || 61
|-
| [[Bert]] || {{party name with colour|Beta}} || East || 2 May 1992 || 62
|-
| [[Chris]] || {{Party name with color|Gamma}} || South || 3 May 1993 || 63
|}"""


class SectionHeaderTests(unittest.TestCase):
    def test_years_are_not_column_headers_or_body_rows(self):
        table = filter_table(extract(YEAR), "en")
        self.assertEqual(table["header"], [["Date", "Place"]])
        self.assertEqual(table["section_years"], ["2004", "2005", "2005"])
        self.assertEqual(table["section_year_links"], {"2005": "2005_season"})
        self.assertEqual(body(table, "text")[1], ["9 February", "Birmingham"])
        projected = project_table(table, [0, 1], [1])
        self.assertEqual(projected["section_years"], ["2004"])
        self.assertEqual(projected["section_year_links"], {})

    def test_years_with_consistent_labels(self):
        for label in ("Singles from {}", "{} entries", "{{{{anchor|{0}}}}}{0}"):
            with self.subTest(label=label):
                markup = YEAR.replace("[[2005 season|2005]]", label.format(2005)).replace("2004", label.format(2004))
                self.assertEqual(extract(markup)["section_years"], ["2004", "2005", "2005"])

    def test_ambiguous_and_non_english_sections_are_left_alone(self):
        for markup in (YEAR.replace("2005]]", "2024–2025]]"),
                       YEAR.replace("2005]]", "2004]]"), YEAR.replace("2004", "In 2004"),
                       YEAR.replace('! colspan="2" | [[2005', '| colspan="2" | [[2005')):
            self.assertNotIn("section_years", extract(markup))
        self.assertNotIn("section_years", extract(YEAR, "itwiki"))

    def test_two_slot_party_template(self):
        filtered = filter_table(extract(PARTY), "en")
        self.assertEqual(filtered["header"], [["Member", "Constituency", "Date", "Age"]])
        self.assertEqual(filtered["text"][1], ["Alice", "North", "1 May 1991", "61"])
        self.assertEqual(filtered["cells"][0][::2], filtered["header"][0])
        self.assertNotIn("row_header_overrides", filtered)
        self.assertNotIn("row_header_overrides", extract(PARTY.replace("colspan=2", "colspan=1")))

    def test_already_expanded_rows_keep_their_own_roles(self):
        explicit = PARTY.replace("{{party name with colour|Beta}}", " || Beta")
        raw = extract(explicit)
        self.assertEqual(raw["row_header_overrides"]["1"], ["Member", "Party", "Party", "Constituency", "Date", "Age"])
        table = project_table(raw, [0, 2, 3], [0, 2, 3])
        self.assertEqual(table["row_header_overrides"], {"0": ["Member", "Party", "Constituency"]})
        self.assertEqual(table["text"][1], ["Bert", "Beta", "East"])

    def test_rowspan_in_party_template_is_not_a_new_party(self):
        markup = PARTY.replace("Alpha}}", "Alpha|rowspan=2}}").replace("{{party name with colour|Beta}} || ", "")
        table = extract(markup)
        self.assertEqual(table["text"][2][1], "East")
        self.assertEqual(table["row_header_overrides"]["1"][1:4], ["Constituency", "Date", "Age"])

    def test_archived_projection_preserves_all_body_coordinates(self):
        source, = wtp.parse(YEAR).tables
        raw = _extract_cells(source, "enwiki", ExtractionOptions(), Tokenizer(), None, False, False)
        rows = [0, 1, 2, 4, 5]
        table = project_table(raw, rows, [0, 1])
        for name in ("entity", "link_status", "types"):
            table[name] = [[(i, j) for j in range(2)] for i in rows]
        old = {field: body(table, field) for field in (*MATRICES, "cells")}
        plan = section_plan(source, raw, rows=rows, columns=[0, 1])
        self.assertTrue(apply_plan(table, plan))
        self.assertEqual(table["section_years"], ["2004", "2005", "2005"])
        for field in old:
            self.assertEqual(old[field], body(table, field))
        with self.assertRaises(ValueError):
            apply_plan(table, plan)


class ArchivedHeadingTests(unittest.TestCase):
    def test_year_rejects_draft_type_even_when_links_identify_real_events(self):
        from utilities.archived_annotations import reconcile_heading_types

        years = ["1994", "1998", "2000"]
        t = {
            "header": [["Year", "Season", "Year"]],
            "text": [["Year", "Season", "Year"]] + [[y] * 3 for y in years],
            "link": [[""] * 3] + [[y + "_NHL_Entry_Draft"] * 2 + [y] for y in years],
            "entity": [[""] * 3] + [["Q" + y, "Q" + y, "Q9" + y] for y in years],
            "types": [[[], [], []]] + [[["Q1130251"], ["Q1130251"], ["Q577"]] for _ in years],
            "col_types": [[["Q1130251", 1]], [["Q1130251", 1]], [["Q577", 1]]],
            "col_type_perfect": ["Q1130251", "Q1130251", "Q577"],
            "col_type_basis": {"0": "old", "1": "keep"},
            "stats": {},
        }
        self.assertEqual(reconcile_heading_types(t), [0])
        self.assertEqual(t["col_type_perfect"], ["", "Q1130251", "Q577"])
        self.assertEqual(t["col_types"][0], [])
        self.assertEqual(t["col_type_basis"], {"1": "keep"})
        self.assertEqual(t["stats"]["found_perfect_types"], 2)
        self.assertEqual(t["stats"]["tot_cols_with_types"], 2)
        self.assertEqual(t["stats"]["count_single_domain"], 1)
        self.assertEqual(t["stats"]["count_multi_domain"], 0)
        self.assertEqual(t["entity"][1][0], "Q1994")
        self.assertEqual(reconcile_heading_types(t), [])
