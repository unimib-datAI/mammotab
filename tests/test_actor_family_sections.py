import unittest

from utilities.actor_family_sections import actor_family_section_item


FAMILY = "Q7705189"
BEATRICE = "Q124351559"


class ActorFamilySectionTests(unittest.TestCase):
    def item(self, *, role="Actor", text="Beatrice Terry", anchor="Beatrice Terry", redirects=None,
             candidates=None, labels=None, type_lookup=None, occupations=None):
        return actor_family_section_item(
            role, text, anchor, FAMILY,
            exact_redirects=redirects or (lambda: ("Beatrice Terry",)),
            label_candidates=candidates or (lambda _: (BEATRICE,)),
            label=labels or (lambda _: "Beatrice Terry"),
            types=type_lookup or (lambda item: {"Q8436"} if item == FAMILY else {"Q5"}),
            occupations=occupations or (lambda _: {"Q33999"}),
        )

    def test_exact_family_section_recovers_the_archived_actor(self):
        self.assertEqual(self.item(), BEATRICE)
        self.assertEqual(self.item(role=" Actors ", anchor="beatrice  terry"), BEATRICE)

    def test_no_catalog_or_wikidata_calls_off_scope(self):
        def unexpected(*_):
            self.fail("out-of-scope link triggered a lookup")

        self.assertIsNone(self.item(role="Family", redirects=unexpected, type_lookup=unexpected))
        self.assertIsNone(self.item(anchor="Family members", redirects=unexpected, type_lookup=unexpected))
        self.assertIsNone(self.item(type_lookup=lambda _: {"Q5"}, redirects=unexpected))

    def test_family_host_never_passes_for_the_named_actor(self):
        self.assertEqual(self.item(redirects=lambda: ()), "")
        self.assertEqual(self.item(redirects=lambda: ("Beatrice Terry", "Mrs Charters")), "")
        self.assertEqual(self.item(redirects=lambda: ("Terry family subsection",)), "")

    def test_requires_a_unique_primary_wikidata_label(self):
        self.assertEqual(self.item(candidates=lambda _: (BEATRICE, "Q99")), "")
        self.assertEqual(self.item(labels=lambda _: "Other label"), "")
        self.assertEqual(self.item(candidates=lambda _: (BEATRICE, "Q99"),
                                   labels=lambda item: "Beatrice Terry" if item == BEATRICE else "Other"), BEATRICE)

    def test_requires_human_and_actor_claims(self):
        self.assertEqual(self.item(occupations=lambda _: {"Q2526255"}), "")
        self.assertEqual(self.item(type_lookup=lambda item: {"Q8436"} if item == FAMILY else {"Q95074"}), "")


if __name__ == '__main__':
    unittest.main()
