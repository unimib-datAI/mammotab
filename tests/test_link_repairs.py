import unittest

from utilities.link_repairs import repair_wikilink, title_matches_repaired_text
from utilities.wikimedia_snapshots import split_link


class LinkRepairTests(unittest.TestCase):
    def test_literal_comments_preserve_title_and_anchor_escapes(self):
        source = "<!-- council # ignored -->1991_Tendring#<!-- note -->By-elections%20%26%20voting"
        repaired = repair_wikilink(source)
        self.assertEqual(repaired, "1991_Tendring#By-elections%20%26%20voting")
        self.assertEqual(split_link(repaired), ("1991 Tendring", "By-elections & voting"))
        self.assertEqual(repair_wikilink("Luhe<!-- name -->_District"), "Luhe_District")

    def test_bidi_marks_in_the_title_and_anchor(self):
        for mark in ("\u200e", "\u200f", "\u202a", "\u202e", "&lrm;", "&rlm;", "&#8206;", "&#x202E;",
                     "%E2%80%8E", "%e2%80%ad", "%26lrm%3B", "%26%23x200f%3b"):
            with self.subTest(mark=mark):
                raw = f"Viry-Châtillon{mark}_Essonne#History{mark}_C%2B%2B"
                repaired = repair_wikilink(raw)
                self.assertEqual(repaired, "Viry-Châtillon_Essonne#History_C%2B%2B")
                self.assertEqual(split_link(repaired), ("Viry-Châtillon Essonne", "History C++"))

    def test_other_invisible_characters_and_literal_colons_stay_intact(self):
        for target in ("\ufeffAphodius_rodrigoi", "\u200cWhite_Dream", "\u2060Gizem_Özkan", "Phys\u2066ics",
                       "Star_Trek:_Red_link&lrm;", ":Category:Physicists", "::Phys<!-- note -->ics", "A&amp;lrm;", "C%2B%2B#History",
                       "<!-- comment -->#Local_section", "Unknown<!-- unterminated"):
            with self.subTest(target=target):
                self.assertIsNone(repair_wikilink(target))

    def test_percent_encoded_markup_is_not_unescaped_as_a_comment(self):
        self.assertIsNone(repair_wikilink("A%3C!--not_a_comment--%3EB"))
        self.assertIsNone(repair_wikilink("Physics%2&lrm;3History"))
        self.assertEqual(repair_wikilink("A%25%25<!-- note -->B%23Section"), "A%25%25B%23Section")

    def test_exact_english_okina_templates_expand_to_a_title_character(self):
        self.assertIsNone(repair_wikilink("Fa{{okina}}a{{okina}}ā"))
        self.assertEqual(repair_wikilink("Fa{{okina}}a{{okina}}ā", expand_okina=True), "Faʻaʻā")
        self.assertEqual(repair_wikilink("Ka{{Okina}}ū,_Hawaii", expand_okina=True), "Kaʻū,_Hawaii")
        self.assertEqual(repair_wikilink("Nuku{{fakau'a}}alofa#History", expand_okina=True), "Nukuʻalofa#History")
        for raw in ("Fa{{okina|a}}a", "Fa{{okina}}a{{unknown}}", "Fa%7B%7Bokina%7D%7Da",
                    "Fa{{{okina}}}a", "Fa{{OKINA}}a", "Template:{{okina}}"):
            with self.subTest(raw=raw):
                self.assertIsNone(repair_wikilink(raw, expand_okina=True))

    def test_okina_title_equivalence_keeps_the_named_entity(self):
        cases = (
            ("Fa{{okina}}a{{okina}}ā", "Faaā", "Faʼaʼā", True),
            ("Kā{{okina}}anapali", "Kāanapali", "Kāʻanapali, Hawaii", True),
            ("{{okina}}Amanave", "Amanave", "ʻĀmanave, American Samoa", True),
            ("Kaua{{okina}}i_Museum", "Kauai Museum", "Albert Spencer Wilcox Building", False),
            ("Hale_Pa{{okina}}i", "Hale Pai", "Lahainaluna High School", False),
            ("<!-- {{okina}} -->Lānaʻi", "Lanai", "Lānaʻi", False),
        )
        for raw, visible, canonical, matches in cases:
            with self.subTest(raw=raw):
                self.assertEqual(title_matches_repaired_text(raw, visible, canonical, canonical, expand_okina=True), matches)
