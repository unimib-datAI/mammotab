import unittest

from utilities.driver_types import refine_driver_type


class DriverTypeTests(unittest.TestCase):
    roster = ("No.", "Driver", "Team", "Make")
    names = ("First Driver", "Second Driver", "Third Driver", "Fourth Driver", "Fifth Driver", "Unknown Driver")

    def setUp(self):
        self.articles = {name: f"Q{i}" for i, name in enumerate(self.names[:-1], 11)}
        self.articles["Example auto race"] = "Q10"
        self.kind = {f"Q{i}": ("Q5",) for i in range(11, 16)}
        self.occ = {f"Q{i}": ("Q378622",) for i in range(11, 16)}
        self.occ["Q11"] = ("Q141",)

    def check(self, *, role=roster, text=names, links=("",) * 6, items=("",) * 6, current=""):
        return refine_driver_type(
            role, 1, current, text, links, items, ("unlinked",) * len(text), source_title="Example auto race",
            canonical_item=lambda title: self.articles.get(title, ""), types=lambda item: self.kind.get(item, ()),
            sports=lambda item: ("Q5386",) if item == "Q10" else (),
            occupations=lambda item: self.occ.get(item, ()),
            ancestors=lambda value, _: {"Q378622"} if value == "Q141" else set(), row_threshold=0.7,
        )

    def test_exact_race_and_independent_occupation_with_one_unknown_name(self):
        self.articles["Unknown Driver"] = "Q16"
        self.kind["Q16"] = ("Q5",)
        self.assertEqual(self.check(), ("Q378622", 5 / 6))

    def test_never_overrides_existing_cta_or_authored_links(self):
        self.assertIsNone(self.check(current="Q5"))
        self.assertIsNone(self.check(links=("Authored_Driver", "", "", "", "", "")))
        self.assertIsNone(self.check(items=("Q11", "", "", "", "", "")))
        self.assertIsNone(self.check(role=("No.", "Driver", "Team", "Score")))

    def test_sparse_unknown_and_nonhuman_titles_are_insufficient(self):
        self.assertIsNone(self.check())
        self.articles["Unknown Driver"] = "Q16"
        self.kind["Q16"] = ("Q4167410",)
        self.assertIsNone(self.check())
        self.kind["Q16"] = ("Q5",)
        self.assertIsNone(self.check(text=("Winner", *self.names[1:])))

    def test_human_name_disambiguation_is_a_missing_vote(self):
        text = self.names[:-1] + ("Another Driver", "Ambiguous Driver", "Eighth Driver", "Ninth Driver", "Tenth Driver")
        for i, name in enumerate(text[5:], 16):
            self.articles[name] = f"Q{i}"
            self.kind[f"Q{i}"] = ("Q5",)
            self.occ[f"Q{i}"] = ("Q378622",)
        self.kind["Q17"] = ("Q22808320",)
        self.assertEqual(self.check(text=text, links=("",) * 10, items=("",) * 10), ("Q378622", 0.9))
