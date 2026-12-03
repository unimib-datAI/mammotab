import unittest

from utilities.venue_redirects import venue_redirect_conflicts


class VenueRedirectTests(unittest.TestCase):
    def test_vetoes_explicit_venue_redirect_to_a_team(self):
        for header, title in (("Stadium", "Benteng_Stadium"), (" Arena ", "Orenburg%20Arena")):
            with self.subTest(header=header, title=title):
                self.assertTrue(venue_redirect_conflicts("redirect", header, title, "Q929522", hierarchy=lambda _: {
                    "Q476028", "Q847017", "Q12973014",
                }))

    def test_venue_and_dual_typed_items_keep_their_coverage(self):
        for types in ({"Q1076486"}, {"Q17350442"}, {"Q12973014", "Q1076486"}, {"Q847017", "Q17350442"}, set()):
            with self.subTest(types=types):
                self.assertFalse(venue_redirect_conflicts("redirect", "Arena", "Virtus_Segafredo_Arena", "Q74856299",
                                                          hierarchy=lambda _: types))

    def test_valid_team_aliases_and_other_link_modes_remain_out_of_scope(self):
        for method, header, title in (
            ("redirect", "Team", "Example_Arena"),
            ("redirect", "Stadium", "Benteng"),
            ("redirect", "Stadium", "Persita_Tangerang#Benteng_Stadium"),
            ("title", "Stadium", "Benteng_Stadium"),
            ("redirect_title", "Stadium", "Benteng_Stadium"),
            ("section", "Stadium", "Benteng_Stadium"),
        ):
            with self.subTest(method=method, header=header, title=title):
                self.assertFalse(venue_redirect_conflicts(method, header, title, "Q929522", hierarchy=None))


if __name__ == "__main__":
    unittest.main()
