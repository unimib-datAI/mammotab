"""Regression cases for CPA role conflicts and near misses."""

from copy import deepcopy
import unittest

from utilities.predicate_guards import filter_predicates, predicate_conflict


def sample(*header):
    return {"source": {"wiki": "enwiki"}, "header": list(header)}


class PredicateGuardTests(unittest.TestCase):
    def assert_rejected(self, prop, *header, pair=(0, 1)):
        table = sample(*header)
        self.assertIsNotNone(predicate_conflict(table, *pair, prop))
        self.assertEqual(filter_predicates(table, {pair: prop}), {})

    def test_elected_district_and_public_office_are_not_birth_roles(self):
        for x, y in (("Incumbent mayor", "Cities"), ("Elected vice mayor", "City/Municipality"),
                     ("Mayor before", "City"), ("Mayoral election", "Municipality"),
                     ("Mayor", "Capital"), ("Mayor", "Commune name"), ("Name", "State of residence"),
                     ("Representative", "District home")):
            with self.subTest(subject=x, target=y):
                self.assert_rejected("P19", [x, y], ["Section", "Section"])
        for header in ([["Mayor", "City"], ["Name", "Place of birth"]],
                       [["Elected mayor", "City of birth"]], [["Name", "Hometown"]],
                       [["City", "Mayor"]], [["Candidate", "Municipality"]]):
            with self.subTest(header=header):
                self.assertIsNone(predicate_conflict(sample(*header), 0, 1, "P19"))

    def test_residence_is_not_a_death_role(self):
        for role in ("city or district represented", "Residence", "Hometown", "Constituency"):
            self.assert_rejected("P20", ["Representative", role])
        self.assertIsNone(predicate_conflict(sample(["Name", "Place of death"],
                                                    ["Full name", "Residence"]), 0, 1, "P20"))

    def test_diplomatic_edges_do_not_describe_parallel_lists(self):
        for headers in (
            [["Largest producer", "Second  LARGEST producer"]],
            [["Country of birth", "Country of birth", "Population"]],
            [["Country", "Country", "Year", "2nd", "3rd"]],
            [["Nationality", "Nationality", "Champion", "Runner-up"]],
            [["Country", "Country", "Winner", "Runner-up"], ["1997"] * 4],
            [["Men's winner", "Women's winner", "Country"]],
            [["Country 3", "Country 1", "Group", "Country 2"]],
            [["Host", "4th", "1st", "2nd", "3rd"]],
            [["Team", "Opponent"]], [["Team", "Team", "Score"]],
            [["Team 1", "Time 2", "Team 2", "Score"], ["A", "B", "B", "2-1"]],
            [["Season’s No. 1", "Season’s No. 2"], ["Nation", "Nation"]],
            [["Nat.", "Ctry.", "Athlete(s)", "Meeting"]],
        ):
            with self.subTest(headers=headers):
                self.assert_rejected("P530", *headers)
                self.assert_rejected("P530", *headers, pair=(1, 0))

    def test_unrelated_columns_in_the_same_table_are_preserved(self):
        headers = ["Country", "Country", "Winner", "Runner-up", "Mission", "Host"]
        props = {(0, 1): "P530", (1, 0): "P47", (0, 5): "P530", (4, 5): "P17"}
        table = sample(headers)
        before = deepcopy((table, props))
        self.assertEqual(filter_predicates(table, props), {(1, 0): "P47", (0, 5): "P530", (4, 5): "P17"})
        self.assertEqual(before, (table, props))
        for row in (["Country", "Country"], ["States", "Visiting country"],
                    ["Team 1", "Time 1", "Team 2", "Score"], ["Country 1", "Country 2"]):
            self.assertIsNone(predicate_conflict(sample(row), 0, 1, "P530"))

    def test_team_placements_and_award_categories(self):
        self.assert_rejected("P47", ["Games", "Games"], ["2nd team", "3rd team"], ["", "T"])
        self.assert_rejected("P461", ["Best director", "Best film"])
        for prop, heads in (("P47", ["Origin", "Destination"]), ("P47", ["2nd team", "2nd team"]),
                            ("P461", ["Term", "Opposite"]), ("P57", ["Best Film", "Best Director"])):
            self.assertIsNone(predicate_conflict(sample(heads), 0, 1, prop))

    def test_only_direct_distinct_mixed_outcomes_in_the_event_column_veto_winner(self):
        header = ["Opponent", "Result", "Score"]
        table = sample(header)
        table["text"] = [header, ["A", "Win", "2-1"], ["B", "Loss", "0-1"], ["A", "Loss", "0-2"]]
        table["entity"] = [["", "", ""], ["Q5", "Q21", ""], ["Q6", "Q22", ""], ["Q5", "Q23", ""]]
        table["link_status"] = [[""] * 3] + [["title", "redirect", ""] for _ in range(3)]
        self.assertEqual(filter_predicates(table, {(1, 0): "P1346"}), {})
        self.assertIsNone(predicate_conflict(table, 0, 1, "P1346"))
        table["link_status"][1][1] = "column_repeat"
        self.assertIsNone(predicate_conflict(table, 1, 0, "P1346"))
        table["link_status"][1][1] = "title"
        table["entity"][1][1] = "Q22"
        self.assertIsNone(predicate_conflict(table, 1, 0, "P1346"))
        table["entity"][1][1] = "Q21"
        table["text"][1][1] = "Loss"
        self.assertIsNone(predicate_conflict(table, 1, 0, "P1346"))
        table["text"][1][1] = "Win"
        table["header"] = [["Winner", "Result", "Score"]]
        self.assertIsNone(predicate_conflict(table, 1, 0, "P1346"))

    def test_english_only_and_incomplete_context(self):
        props = {(0, 1): "P19"}
        bare = {"header": [["Mayor", "City"]]}
        self.assertEqual(filter_predicates(bare, props), props)
        self.assertEqual(filter_predicates(bare, props, wiki="enwiki"), {})
        self.assertEqual(filter_predicates(sample(["Mayor", "City"]), props, wiki="frwiki"), props)
        self.assertEqual(filter_predicates(sample(["Mayor"]), props), props)
        self.assertEqual(filter_predicates(sample(), props), props)
