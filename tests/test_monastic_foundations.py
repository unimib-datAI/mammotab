import unittest

from utilities.monastic_foundations import monastic_foundation_conflicts


class MonasticFoundationTests(unittest.TestCase):
    def conflicts(self, text, label, types=(), *, title="List of monastic houses in Cornwall", header="Foundation"):
        return monastic_foundation_conflicts(title, header, text, "Q1", label=lambda _: label, types=lambda _: types)

    def test_vetoes_contextual_locality_castle_and_well(self):
        for text, label, types in (
            ("Manaccan Monastery", "Manaccan", ("Q532", "Q1115575")),
            ("Tintagel Monastery", "Tintagel Castle", ("Q109607", "Q23413")),
            ("Truro Blackfriars", "St Dominic's Holy Well", ()),
            ("Plymouth Greyfriars", "Plymouth", ("Q515",)),
        ):
            with self.subTest(text=text):
                self.assertTrue(self.conflicts(text, label, types))

    def test_vetoes_component_only_when_foundation_is_the_mention(self):
        self.assertTrue(self.conflicts("Wetheral Priory", "Wetheral Priory Gatehouse", ("Q277760",)))
        self.assertFalse(self.conflicts("Wetheral Priory Gatehouse", "Wetheral Priory Gatehouse", ("Q277760",)))
        self.assertFalse(self.conflicts("Example Priory", "Example Priory Gatehouse", ("Q277760", "Q2750108")))

    def test_keeps_real_foundations_and_untyped_targets(self):
        for text, label, types in (
            ("Scilly Priory", "Tresco Priory", ("Q2750108", "Q1701174")),
            ("Newstead Priory", "Newstead Abbey", ("Q115154345", "Q2750108")),
            ("Armathwaite Nunnery", "Armathwaite Nunnery", ("Q486972",)),
            ("St Radegund's Abbey", "St. Radegund's Abbey", ("Q811979",)),
            ("Example Monastery", "Example", ()),
        ):
            with self.subTest(text=text):
                self.assertFalse(self.conflicts(text, label, types))

    def test_checks_only_explicit_foundations_in_the_source_family(self):
        for title, header, text in (
            ("List of villages in Cornwall", "Foundation", "Manaccan Monastery"),
            ("List of monastic houses in Cornwall", "Location", "Manaccan Monastery"),
            ("List of monastic houses in Cornwall", "Foundation", "Manaccan"),
        ):
            with self.subTest(title=title, header=header, text=text):
                self.assertFalse(monastic_foundation_conflicts(
                    title, header, text, "Q6746591", label=None, types=None,
                ))


if __name__ == "__main__":
    unittest.main()
