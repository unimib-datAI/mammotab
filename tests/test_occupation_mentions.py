import unittest

from utilities.occupation_mentions import occupation_mention


FDNY = "Q283207"
FIREFIGHTER = "Q107711"


class OccupationMentionTests(unittest.TestCase):
    def mention(self, header="Job", text="firefighter", **overrides):
        context = {
            "hierarchy": lambda item: {"Q6498663", "Q43229"},
            "names": lambda item: ("New York City Fire Department", "FDNY"),
            "canonical_item": lambda title: FIREFIGHTER if title == "Firefighter" else "",
            "label": lambda item: "firefighter",
            "types": lambda item: ("Q28640", "Q12737077"),
        }
        return occupation_mention(header, text, FDNY, **{**context, **overrides})

    def test_exact_occupation_roles_recover_a_directly_typed_occupation(self):
        for heading in ("job", "Occupation", "  PROFESSION "):
            with self.subTest(heading=heading):
                self.assertEqual(self.mention(header=heading, text=" firefighter "), FIREFIGHTER)

    def test_named_organizations_are_preserved(self):
        for visible in ("FDNY", "New York City Fire Department"):
            with self.subTest(visible=visible):
                self.assertEqual(self.mention(text=visible, canonical_item=lambda title: self.fail(title)), "")
        self.assertEqual(self.mention(names=lambda item: ("Firefighter",)), "")

    def test_no_candidate_without_every_piece_of_evidence(self):
        self.assertEqual(self.mention(header="Employer"), "")
        self.assertEqual(self.mention(text="firefighter, ladder 11"), "")
        self.assertEqual(self.mention(hierarchy=lambda item: {"Q5"}), "")
        self.assertEqual(self.mention(canonical_item=lambda title: ""), "")
        self.assertEqual(self.mention(canonical_item=lambda title: FDNY), "")
        self.assertEqual(self.mention(label=lambda item: "Volunteer firefighter"), "")
        self.assertEqual(self.mention(types=lambda item: ("Q107711", "Q4167410")), "")
