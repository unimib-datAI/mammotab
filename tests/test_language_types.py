"""Verify the column type inferred from directly linked film languages."""

import unittest

from utilities.language_types import LANGUAGE_TYPE, refine_language_type


class FilmLanguageTypeTests(unittest.TestCase):
    def setUp(self):
        self.names = {"Hindi": ("Q1568",), "Tamil": ("Q5885", "Q774365"), "English": ("Q1860",)}
        self.types = {"Q1568": ("Q1288568",), "Q5885": ("Q33742",), "Q1860": ("Q33742",),
                      "Q774365": ("Q4167410",), "Q10": ("Q11424",), "Q11": ("Q11424",), "Q12": ("Q471839",)}
        self.parents = {"Q1288568": {"Q20162172", LANGUAGE_TYPE}, "Q33742": {"Q20162172", LANGUAGE_TYPE},
                        "Q471839": {"Q11424"}}
        self.languages = {"Q10": ("Q1568",), "Q11": ("Q5885",), "Q12": ("Q1860", "Q1568")}
        self.text = [("Work A", "Hindi"), ("Work B", "Tamil"), ("Work C", "English")]
        self.entities = [("Q10", ""), ("Q11", "Q5885"), ("Q12", "")]
        self.statuses = [("title", "unlinked"), ("redirect", "title"), ("title", "unlinked")]

    def infer(self, headings=("Film(s)", "Language(s)"), current_type="", threshold=1):
        return refine_language_type(
            headings, 1, current_type, self.text, self.entities, self.statuses,
            label_candidates=lambda value: self.names.get(value, ()), types=lambda item: self.types.get(item, ()),
            ancestors=lambda kind, _: self.parents.get(kind, set()),
            film_languages=lambda film: self.languages.get(film, ()), direct_evidence={"title", "redirect"},
            row_threshold=threshold,
        )

    def test_exact_typed_language_names_and_direct_film_claims(self):
        self.assertEqual(self.infer(), (LANGUAGE_TYPE, 1))
        self.assertEqual(self.infer(("Film", "Language")), (LANGUAGE_TYPE, 1))

    def test_existing_type_and_non_film_roles_are_retained(self):
        self.assertIsNone(self.infer(current_type="Q33742"))
        self.assertIsNone(self.infer(("Film", "Programming language")))
        self.assertIsNone(self.infer(("University", "Language")))
        self.assertIsNone(self.infer(("Film", "Language", "Movie")))

    def test_requires_independent_direct_film_links(self):
        self.statuses[0] = ("context", "unlinked")
        self.assertIsNone(self.infer(threshold=0.6))

    def test_requires_distinct_films_and_languages(self):
        self.entities[2] = self.entities[0]
        self.text[2] = self.text[0]
        self.assertIsNone(self.infer(threshold=0.6))
        self.entities[2] = ("Q12", "")
        self.text[1] = ("Work B", "Hindi")
        self.entities[1] = ("Q11", "")
        self.languages["Q11"] = ("Q1568",)
        self.assertIsNone(self.infer(threshold=0.6))

    def test_ambiguous_language_names_require_unique_typed_candidate(self):
        self.names["Tamil"] = ("Q5885", "Q1860")
        self.assertIsNone(self.infer(threshold=0.6))

    def test_disagreeing_statements_composite_mentions_and_conflicting_links_do_not_vote(self):
        self.text += [self.text[0]] * 7 + [("Work C", "English / Hindi"), ("Work C", "Tamil"), self.text[1]]
        self.entities += [self.entities[0]] * 7 + [("Q12", ""), ("Q12", ""), ("Q11", "Q1860")]
        self.statuses += [self.statuses[0]] * 10
        self.assertEqual(self.infer(threshold=0.6), (LANGUAGE_TYPE, 10 / 13))


if __name__ == "__main__":
    unittest.main()
