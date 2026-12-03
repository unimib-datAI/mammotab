import unittest

from utilities.actor_types import ACTOR_TYPE, HUMAN_TYPE, refine_actor_type


class ActorTypeTests(unittest.TestCase):
    def setUp(self):
        self.occupations = {"Q1": (ACTOR_TYPE,), "Q2": ("Q10800557",), "Q3": (ACTOR_TYPE,)}

    def ancestors(self, item, hops):
        self.assertEqual(hops, 3)
        return {ACTOR_TYPE} if item == "Q10800557" else set()

    def infer(self, entities, heading="Actor", current=HUMAN_TYPE, threshold=0.6):
        return refine_actor_type(heading, current, entities, occupations=lambda item: self.occupations.get(item, ()),
                                 ancestors=self.ancestors, row_threshold=threshold)

    def test_refines_human_when_direct_and_inherited_occupations_agree(self):
        self.assertEqual(self.infer(["Q1", "Q2", "Q3", "Q3", ""], heading=" Actors "), (ACTOR_TYPE, 0.8))

    def test_requires_exact_heading_and_prior_human_type(self):
        entities = ["Q1", "Q2", "Q3"]
        for heading in ("Character", "Actor/actress", "Cast", "Actor role", None):
            with self.subTest(heading=heading):
                self.assertIsNone(self.infer(entities, heading=heading))
        self.assertIsNone(self.infer(entities, current="Q11424"))
        self.assertIsNone(self.infer(entities, current=""))

    def test_requires_three_distinct_entities_and_existing_row_coverage(self):
        self.assertIsNone(self.infer(["Q1", "Q1", "Q2", "Q2"]))
        self.assertIsNone(self.infer(["Q1", "Q2", "Q3", "", "", "NIL"]))
        self.assertIsNone(self.infer(["Q1", "Q2", "Q3", ""], threshold=0.8))

    def test_requires_actor_occupations_for_at_least_95_percent_of_distinct_entities(self):
        entities = [f"Q{i}" for i in range(1, 21)]
        self.occupations.update({item: (ACTOR_TYPE,) for item in entities[3:19]})
        self.assertEqual(self.infer(entities), (ACTOR_TYPE, 0.95))
        self.occupations.pop("Q19")
        self.assertIsNone(self.infer(entities + ["Q1"] * 10))


if __name__ == "__main__":
    unittest.main()
