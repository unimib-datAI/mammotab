"""Use calendar-year evidence for literal Year columns."""

import unittest

from utilities.tables import year_type_evidence


class YearTypeEvidenceTests(unittest.TestCase):
    years = ("1998", "1995", "1996")
    links = ("1998_NFL_season", "1995_NFL_season", "1996_NFL_season")
    entities = ("Q507929", "Q2609413", "Q979803")
    kinds = (("Q27020041",),) * 3

    def test_mask_reliably_detected_edition_votes(self):
        links = ("1998%20NFL%20season#Playoffs", *self.links[1:])
        self.assertEqual(year_type_evidence(" Year ", self.years, links, self.entities, self.kinds), ((), (), ()))

    def test_mask_edition_votes_with_an_exact_trailing_year(self):
        links = tuple(f"Dynamite_Duumvirate_Tag_Team_Title_Tournament_({year})" for year in self.years)
        self.assertEqual(year_type_evidence("Year", self.years, links, self.entities, self.kinds), ((), (), ()))
        self.assertIs(year_type_evidence("Season", self.years, links, self.entities, self.kinds), self.kinds)

    def test_keep_editions_when_a_trailing_year_does_not_match(self):
        links = ("Tournament_(1997)", "Tournament_(1995)", "Tournament_(1996)")
        self.assertIs(year_type_evidence("Year", self.years, links, self.entities, self.kinds), self.kinds)

    def test_numeric_division_membership_years_do_not_vote_for_season_type(self):
        links = tuple(f"{year}_NCAA_Division_III_football_season" for year in self.years)
        self.assertEqual(year_type_evidence("Joined Division III", self.years, links, self.entities, self.kinds),
                         ((), (), ()))
        self.assertIs(year_type_evidence("Football season", self.years, links, self.entities, self.kinds), self.kinds)
        self.assertIs(year_type_evidence("Joined Division II", self.years, links, self.entities, self.kinds), self.kinds)

    def test_keep_calendar_year_with_season_navigation(self):
        text = (*self.years, "2020", "2024", "—")
        links = (*self.links, "2020", "2024#Events", "")
        entities = (*self.entities, "Q25337", "Q49619", "")
        year_kinds = (("Q3186692", "Q19828"), ("Q3186692",), ())
        kinds = (*self.kinds, *year_kinds)
        self.assertEqual(year_type_evidence("Year", text, links, entities, kinds), ((), (), (), *year_kinds))

    def test_keep_named_season_and_election_columns(self):
        for header in ("Season", "Election", ""):
            with self.subTest(header=header):
                self.assertIs(year_type_evidence(header, self.years, self.links, self.entities, self.kinds), self.kinds)

    def test_keep_a_column_with_a_season_range(self):
        years = ("1997–98", *self.years[1:])
        self.assertIs(year_type_evidence("Year", years, self.links, self.entities, self.kinds), self.kinds)

    def test_keep_a_column_with_unclear_link_targets(self):
        links = ("38th_annual_Awards", *self.links[1:])
        self.assertIs(year_type_evidence("Year", self.years, links, self.entities, self.kinds), self.kinds)

    def test_repeated_editions_do_not_supply_three_distinct_votes(self):
        entities = (self.entities[0], self.entities[0], self.entities[2])
        self.assertIs(year_type_evidence("Year", self.years, self.links, entities, self.kinds), self.kinds)

    def test_literal_years_linked_to_two_ordinal_creative_arts_awards_keep_calendar_evidence(self):
        years = ("2010", "2010", "2011", "2012", "—")
        links = ("62nd_Primetime_Creative_Arts_Emmy_Awards",) * 2 + (
            "63rd_Primetime_Creative_Arts_Emmy_Awards", "2012#Events", "",
        )
        entities = ("Q30682268", "Q30682268", "Q4641982", "Q1994", "")
        kinds = (("Q4504495",),) * 3 + (("Q3186692",), ())
        self.assertEqual(year_type_evidence("Year", years, links, entities, kinds),
                         ((), (), (), ("Q3186692",), ()))
        self.assertEqual(year_type_evidence("Year", ("2010", "2010", "2010", "2012", "—"), links, entities, kinds),
                         kinds)
        self.assertIs(year_type_evidence("Ceremony", years, links, entities, kinds), kinds)

    def test_ordinal_claims_require_the_exact_award_family_and_whole_article_link(self):
        years = ("2010", "2011")
        entities = ("Q30682268", "Q4641982")
        known_target = "62nd_Primetime_Creative_Arts_Emmy_Awards"
        other_title = "63rd_Primetime_Emmy_Awards"
        kinds = (("Q4504495",),) * 2
        for link in (other_title, "63rd_Primetime_Creative_Arts_Emmy_Awards#Winners"):
            with self.subTest(link=link):
                self.assertIs(year_type_evidence("Year", years, (known_target, link), entities, kinds), kinds)
