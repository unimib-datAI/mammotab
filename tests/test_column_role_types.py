import unittest

from utilities.column_role_types import navigation_type_evidence, refine_repeated_location_type


class ColumnNavigationTests(unittest.TestCase):
    def test_exact_episode_notation_excludes_whole_season_types(self):
        types = (("Q100269041",), ("Q100269041",), ("Q21191270",), ("Q100269041",))
        rows = (("1x21", "Named episode"), ("2x14", "Another named episode"), ("2x15", "Third title"),
                ("1x16", "Season 1"))
        links = ("Show_(season_1)", "Show_(season_2)#Another_named_episode", "Third_title", "Show_(season_1)")
        result = navigation_type_evidence(("#", "Episode"), 1, rows, links, types, ("redirect",) * 4)
        self.assertEqual(result, ((), (), *types[2:]))
        self.assertIs(navigation_type_evidence(("#", "Season"), 1, rows, links, types, ("redirect",) * 4), types)

    def test_episode_number_and_same_season_context_are_separate_signals(self):
        types = (("Q3464665",),) * 5
        rows = (
            ("", "Episode 61"), ("Survivor: Micronesia", "If It Smells Like a Rat, Give It Cheese"),
            ("Other show", "An unrelated but named episode"), ("", "544 (28.19)"), ("", "544 (28.19)"),
        )
        links = ("Golpe_de_Sorte_(season_2)#ep61", "Survivor:_Micronesia#ep242", "Survivor:_Micronesia#ep243",
                 "Saturday_Night_Live_season_28#show544", "Saturday_Night_Live_season_31#show544")
        result = navigation_type_evidence(("Season", "Episode"), 1, rows, links, types, ("title",) * 5)
        self.assertEqual(result, ((), (), types[2], (), types[-1]))

    def test_group_qualifier_sections_are_distinct_from_standalone_group_items(self):
        rows = (("A",), ("8",), ("B",), ("C",), ("AS",), ("B",))
        types = (("Q2122052",),) * 4 + (("Q2122052", "Q57733494"),) * 2
        links = (
            "2022_World_Cup_qualification#Group_A", "2010_UEFA_U17_qualifying_round#Group_8",
            "2023_UEFA_U21_qualification_Group_B", "2022_World_Cup_qualification#Group_D",
            "1958_Thomas_Cup_qualification#Asian_Zone", "1969_Uber_Cup_qualification#Asian_Zone",
        )
        statuses = ("title",) * 6
        result = navigation_type_evidence(("Group",), 0, rows, links, types, statuses)
        self.assertEqual(result, ((), (), *types[2:4], (), ()))
        self.assertEqual(navigation_type_evidence(("Group",), 0, rows, links, types, ("section",) * 6), types)


class RepeatedLocationTests(unittest.TestCase):
    def test_use_common_class_only_when_named_locations_disagree_on_specific_type(self):
        locations = ("Mexico City, Mexico", "Mexico City, Mexico", "Puebla, Puebla")
        links = ("Mexico_City,_Mexico", "Mexico_City,_Mexico", "Puebla,_Puebla")
        items = ("Q1489", "Q1489", "Q125293")
        types = (("Q1422929", "Q486972"),) * 2 + (("Q486972",),)
        statuses = ("redirect",) * 3
        self.assertEqual(refine_repeated_location_type("Location", "Q1422929", locations, links, items, types,
                                                      statuses, hierarchy=set), "Q486972")
        self.assertIsNone(refine_repeated_location_type(
            "Location", "Q1422929", locations, (*links[:2], "Puebla,_Puebla#History"), items, types, statuses, hierarchy=set,
        ))
        self.assertIsNone(refine_repeated_location_type(
            "Location", "Q1422929", locations[:2], links[:2], items[:2], types[:2], statuses[:2], hierarchy=set,
        ))
