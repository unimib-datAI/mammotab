import unittest

from utilities.venue_types import SPORTS_VENUE, STADIUM, refined_venue_type


BUILT_STRUCTURE = "Q811979"
BASEBALL_VENUE = "Q595452"


class VenueTypeTests(unittest.TestCase):
    parents = {
        STADIUM: {SPORTS_VENUE, BUILT_STRUCTURE},
        SPORTS_VENUE: {BUILT_STRUCTURE},
        BASEBALL_VENUE: {STADIUM, SPORTS_VENUE, BUILT_STRUCTURE},
    }

    def refine(self, types, *, header="Stadium", current=BUILT_STRUCTURE, items=None, statuses=None, ancestors=None):
        items = items if items is not None else [f"Q{item}" for item in range(1, len(types) + 1)]
        statuses = statuses if statuses is not None else ["title"] * len(items)
        return refined_venue_type(
            header, current, items, types, statuses,
            ancestors=ancestors or (lambda kind, hops: self.parents.get(kind, set())),
            direct_evidence={"title", "redirect", "redirect_title", "section"},
            row_threshold=min(1., .6 + .4 / max(len(items) - 2, 1)),
        )

    def test_southern_league_refines_to_sports_venue(self):
        types = [(SPORTS_VENUE,)] * 5 + [(BASEBALL_VENUE,)] * 2 + [(BUILT_STRUCTURE,)]
        self.assertEqual(self.refine(types), (SPORTS_VENUE, 7 / 8))

    def test_stadium_heading_prefers_supported_stadium_subtype(self):
        types = [(STADIUM,)] * 4 + [(BASEBALL_VENUE,)] + [(SPORTS_VENUE,)] * 2
        self.assertEqual(self.refine(types, current=SPORTS_VENUE), (STADIUM, 5 / 7))
        self.assertEqual(self.refine(types, header="Arena"), (SPORTS_VENUE, 1.0))

    def test_no_refinement_for_repeated_values_without_three_distinct_supporters(self):
        types = [(SPORTS_VENUE,)] * 6 + [(BUILT_STRUCTURE,)] * 2
        items = ["Q1"] * 5 + ["Q2", "Q3", "Q4"]
        self.assertIsNone(self.refine(types, items=items))

    def test_counts_only_directly_linked_types_and_retains_all_rows_in_coverage(self):
        types = [(SPORTS_VENUE,)] * 6 + [(), ()]
        self.assertEqual(self.refine(types), (SPORTS_VENUE, 6 / 8))
        statuses = ["redirect"] * 4 + ["row_p115"] * 2 + ["unlinked"] * 2
        self.assertIsNone(self.refine(types, statuses=statuses))

    def test_requires_distinct_quorum_even_when_the_supporting_item_repeats(self):
        types = [(SPORTS_VENUE,)] * 12 + [(BUILT_STRUCTURE,)] * 3
        items = ["Q1"] * 10 + ["Q2", "Q3", "Q4", "Q5", "Q6"]
        self.assertIsNone(self.refine(types, items=items))

    def test_keeps_unsupported_ancestry_and_other_headings_out_of_scope(self):
        types = [(STADIUM,)] * 5
        self.assertIsNone(self.refine(types, header="Home city"))
        self.assertIsNone(self.refine(types, current=""))
        self.assertIsNone(self.refine(types, current="Q5"))
        self.assertIsNone(self.refine(types, current=STADIUM))
        self.assertIsNone(self.refine(types, ancestors=lambda kind, hops: {BUILT_STRUCTURE} if kind == STADIUM else set()))


if __name__ == "__main__":
    unittest.main()
