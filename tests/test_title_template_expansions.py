import unittest

from utilities.title_template_expansions import expand_title_template


class TitleTemplateExpansionTests(unittest.TestCase):
    def test_expands_only_observed_literal_templates(self):
        examples = (
            ("Wellington{{Ndash}}Peel_ministry", "Wellington–Peel ministry"),
            ("Award_{{endash}}_South", "Award – South"),
            ("Liberal{{en-dash}}National_Coalition", "Liberal–National Coalition"),
            ("Film{{snd}}Part_1", "Film – Part 1"),
            ("Belgrade_Fair_{{Spaced_ndash}}_Hall_1", "Belgrade Fair – Hall 1"),
            ("Artem{{softsign}}ev_(crater)", "Artemʹev (crater)"),
            ("Chiang_K{{wg-apos}}ui_(crater)", "Chiang Kʻui (crater)"),
            ("Chŏng_Ch{{hamza}}ŏl_(crater)", "Chŏng Chʼŏl (crater)"),
            ("Ba{{ayin}}het_Corona", "Baʽhet Corona"),
        )
        for raw, title in examples:
            with self.subTest(raw=raw):
                self.assertEqual(expand_title_template(raw).link, title)

    def test_visible_equivalence_only_changes_the_template_mark(self):
        title = expand_title_template("Rosenborggade_7{{ndash}}9")
        for visible in ("Rosenborggade 79", "Rosenborggade 7-9", "Rosenborggade 7–9"):
            self.assertTrue(title.matches_visible(visible))
        title = expand_title_template("Kuan_Han-Ch{{wg-apos}}ing_(crater)")
        self.assertTrue(title.matches_visible("Kuan Han-Ching", qualifier=" (crater)"))
        self.assertTrue(title.matches_visible("Kuan Han-Ch'ing", qualifier=" (crater)"))
        self.assertFalse(title.matches_visible("Kuan HanChing", qualifier=" (crater)"))
        self.assertFalse(title.matches_visible("Kuan Han-Ching"))
        self.assertFalse(expand_title_template("{{hamza}}").matches_visible(""))

    def test_redirect_identity_retains_title_words_dates_and_mark(self):
        macula = expand_title_template("Meng-p{{wg-apos}}o_Macula")
        self.assertTrue(macula.matches_terminal("Meng-pʽo Macula"))
        self.assertFalse(macula.matches_terminal("Meng-po Macula"))
        crater = expand_title_template("Yangel{{softsign}}_(crater)")
        self.assertTrue(crater.matches_terminal("Yangelʹ", qualifier=" (crater)"))
        self.assertFalse(crater.matches_terminal("Yangelʹ"))
        self.assertFalse(expand_title_template("Rima_Yangel{{softsign}}").matches_terminal("Yangelʹ"))
        self.assertFalse(expand_title_template("Ma{{ayin}}at").matches_terminal("Maat"))
        dates = expand_title_template("Herman_Løvenskiold_(1783{{ndash}}1852)")
        self.assertFalse(dates.matches_terminal("Herman Løvenskiold (1783–1825)"))

    def test_partial_address_requires_one_number_of_the_expanded_range(self):
        property_range = expand_title_template("Kronprinsessegade_22{{ndash}}24")
        for label in ("Kronprinsessegade 22", "Kronprinsessegade 24"):
            self.assertTrue(property_range.partial_address(label))
        for label in ("Kronprinsessegade 22–24", "Kronprinsessegade 26", "Other street 22", "Kronprinsessegade 22A"):
            self.assertFalse(property_range.partial_address(label))
        spaced = expand_title_template("Sankt_Annæ_Gade_20{{snd}}22")
        self.assertTrue(spaced.partial_address("Sankt Annæ Gade 22"))
        other_mark = expand_title_template("San{{hamza}}a_10–12")
        self.assertFalse(other_mark.partial_address("Sanʼa 10"))

    def test_unverified_markup_is_left_untouched(self):
        for raw in (
            "Title{{!}}Alias", "{{party shortname|Military rule}}", "Title{{ndash|x}}Name",
            "Title{{NDASH}}Name", "Title{{{ndash}}}Name", "Title{{ndash}}Name{{shy}}",
            "Title{{ndash}}Name{{ndash}}Here", "Title{{ndash}}Name#Section",
            "Title{{ndash}}Name%23Section", "Template:Title{{ndash}}Name", ":Title{{ndash}}Name",
            "A%7B%7Bndash%7D%7DB", "Title{{ndash}}Name|Alias", "Title{{ndash}}Name<!--comment-->",
        ):
            with self.subTest(raw=raw):
                self.assertIsNone(expand_title_template(raw))
