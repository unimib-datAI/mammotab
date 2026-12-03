import unittest

import wikitextparser as wtp

from utilities.visible_cell_qualifiers import (
    abbreviation_text,
    biographical_link,
    has_abbreviation_template,
    has_birth_death_header_markup,
    is_birth_death_header,
)


class VisibleCellQualifierTests(unittest.TestCase):
    def test_only_the_displayed_abbreviation_is_used(self):
        marked_up = "{{Template:ABBR|1=No.|2=Number}}"
        self.assertTrue(has_abbreviation_template(marked_up))
        template, = wtp.parse(marked_up).templates
        self.assertEqual(abbreviation_text(template), "No.")
        self.assertFalse(has_abbreviation_template("{{Abbrlink|No.|Number}}"))
        missing, = wtp.parse("{{Abbreviation|2=Number}}").templates
        self.assertIsNone(abbreviation_text(missing))

    def test_abbreviation_inside_source_link_keeps_visible_parameter(self):
        raw = "[[Levelling seat|{{Abbr|Lev.|Levelling}}]]"
        self.assertTrue(has_abbreviation_template(raw))
        template, = wtp.parse(raw).templates
        self.assertEqual(raw.replace(template.string, abbreviation_text(template)), "[[Levelling seat|Lev.]]")

    def test_role_is_scoped_to_name_with_birth_and_death(self):
        self.assertTrue(has_birth_death_header_markup("!Name<br>(birth–death)"))
        self.assertTrue(has_birth_death_header_markup("!Name<br>(birth&ndash;death)"))
        self.assertTrue(is_birth_death_header("Name   (birth-death)"))
        self.assertFalse(is_birth_death_header("Name"))
        self.assertFalse(is_birth_death_header("Party"))
        self.assertFalse(is_birth_death_header("Name (term years)"))

    def test_recognizes_year_range_and_rendered_name_as_separate_parts(self):
        raw = "'''[[John Adams]]'''<br>(1735–1826)<br>"
        self.assertEqual(biographical_link(wtp.parse(raw)), "John_Adams")
        raw = "[[Example Person|Surname]]<br /> (1951 — 2000)"
        self.assertEqual(biographical_link(wtp.parse(raw)), "Example_Person")

    def test_recognizes_live_presidents_birth_year_without_changing_markup(self):
        examples = {
            "'''[[Bill Clinton]]'''<br>({{Born in|1946}})<br>": "Bill_Clinton",
            "'''[[Barack Obama]]'''<br/>({{Born in|1=1961}})": "Barack_Obama",
            "'''[[Donald Trump]]'''<br>({{Born in|1946}})<br>''2nd term''<br>": "Donald_Trump",
        }
        for raw, target in examples.items():
            with self.subTest(raw=raw):
                cell = wtp.parse(raw)
                self.assertEqual(biographical_link(cell), target)
                self.assertEqual(cell.string, raw)

    def test_recognizes_the_same_person_in_either_of_two_terms(self):
        for term in ("1st term", "2nd term"):
            with self.subTest(term=term):
                raw = f"'''[[Grover Cleveland]]'''<br>(1837–1908)<br>''{term}''<br>"
                self.assertEqual(biographical_link(wtp.parse(raw)), "Grover_Cleveland")

    def test_leaves_non_biographical_or_ambiguous_link_cells_untouched(self):
        for raw in (
            "[[John Adams]] (1735–1826)",
            "President [[John Adams]]<br>(1735–1826)",
            "'''[[John Adams]]<br>(1735–1826)",
            "[[John Adams]]<br>(1735–1826) or [[John Quincy Adams]]",
            "[[John Adams]]<br>(1826–1735)",
            "[[John Adams]]<br>(1735–1826)<br>second term",
            "[[John Adams]]<br>(1735–1826)<br>''1st term of Congress''",
            "[[John Adams]]<br>''1st term''",
            "[[Example Person]]<br>({{Born in|0000}})",
            "[[Example Person]]<br>({{Born in|1980|extra}})",
            "[[Example Person]]<br>({{Born in|c. 1980}})",
            "[[John Adams#Early life|John Adams]]<br>(1735–1826)",
            "[[File:John Adams.jpg|John Adams]]<br>(1735–1826)",
        ):
            with self.subTest(raw=raw):
                self.assertEqual(biographical_link(wtp.parse(raw)), "")


if __name__ == "__main__":
    unittest.main()
