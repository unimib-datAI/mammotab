"""Check that film-score column evidence stays within its verified role."""

from copy import deepcopy
import unittest

from utilities.composer_types import COMPOSER_TYPE, refine_composer_type, refine_sibling_composer_types


class FilmComposerTypeTests(unittest.TestCase):
    def setUp(self):
        self.names = {"Alex": ("Q20",), "Bailey": ("Q21", "Q24"), "Cameron": ("Q22",)}
        self.types = {"Q10": ("Q11424",), "Q11": ("Q11424",), "Q12": ("Q471839",), "Q13": ("Q11424",),
                      "Q20": ("Q5",), "Q21": ("Q5",), "Q22": ("Q5",), "Q23": ("Q5",), "Q24": ("Q215380",)}
        self.parents = {"Q471839": {"Q11424"}, "Q193977": {"Q11424"}, "Q106807832": {COMPOSER_TYPE}}
        self.credits = {"Q10": ("Q20",), "Q11": ("Q21", "Q24"), "Q12": ("Q22",), "Q13": ("Q20",)}
        self.occupations = {"Q20": (COMPOSER_TYPE,), "Q21": ("Q106807832",), "Q22": (COMPOSER_TYPE,),
                            "Q23": ("Q822146",), "Q24": (COMPOSER_TYPE,)}
        self.text = [("Work A", "Alex"), ("Work B", "Bailey"), ("Work C", "Cameron"), ("Work D", "Alex")]
        self.entities = [("Q10", "Q20"), ("Q11", ""), ("Q12", ""), ("Q13", "")]
        self.statuses = [("title", "title"), ("redirect", "unlinked"), ("title", "unlinked"), ("title", "unlinked")]

    def infer(self, headings=("Film", "Score composer"), prior="", threshold=0.75):
        return refine_composer_type(
            headings, 1, prior, self.text, self.entities, self.statuses,
            label_candidates=lambda value: self.names.get(value, ()), types=lambda item: self.types.get(item, ()),
            ancestors=lambda kind, _: self.parents.get(kind, set()), film_composers=lambda film: self.credits.get(film, ()),
            occupations=lambda item: self.occupations.get(item, ()), direct_evidence={"title", "redirect"},
            row_threshold=threshold,
        )

    def test_p86_and_occupations_support_cta_without_mutating_cea(self):
        original_entities = deepcopy(self.entities)
        self.assertEqual(self.infer(), (COMPOSER_TYPE, 1))
        self.assertEqual(self.infer(("Film", "Composer(s)"), prior="Q5"), (COMPOSER_TYPE, 1))
        self.assertEqual(self.entities, original_entities)

    def test_mixed_credit_role_and_existing_other_type_are_left_alone(self):
        self.assertIsNone(self.infer(("Film", "Composed by")))
        self.assertIsNone(self.infer(("Film", "Music / Lyrics")))
        self.assertIsNone(self.infer(("Film", "Composer"), prior="Q215380"))

    def test_non_human_and_linked_lyricist_veto_inference(self):
        for credit in ('Q23', 'Q24'):
            with self.subTest(credit=credit):
                self.entities[-1] = ('Q13', credit)
                self.assertIsNone(self.infer())

    def test_inferred_film_and_music_video_do_not_supply_evidence(self):
        self.statuses[2] = ('context', 'unlinked')
        self.assertIsNone(self.infer())
        self.statuses[2] = ('title', 'unlinked')
        self.types['Q12'] = ('Q193977',)
        self.assertIsNone(self.infer())

    def test_repeated_film_or_few_distinct_composers_do_not_supply_coverage(self):
        self.text[2] = ('Work B', 'Bailey')
        self.entities[2] = ('Q11', '')
        self.assertIsNone(self.infer())

    def test_conflicting_named_link_or_compound_mention_cannot_vote(self):
        self.entities[2] = ('Q12', 'Q20')
        self.assertIsNone(self.infer())
        self.entities[2] = ('Q12', '')
        self.text[2] = ('Work C', 'Cameron / Alex')
        self.assertIsNone(self.infer())

    def sibling_table(self, *, donor=False, headings=('Film', 'Year', 'Score composer')):
        header = [list(headings)]
        years = ['1960', '1961', '1962', '1963']
        sources = [[title, year, 'Unrelated donor credit'] if donor else [title + '  (soundtrack)', year, artist]
                   for (title, artist), year in zip(self.text, years)]
        return {
            'header': header, 'text': header + sources,
            'link': [[''] * 3] + [[title if donor else '', '', ''] for title, _ in self.text],
            'entity': [[''] * 3] + [[row[0] if donor else '', '', ''] for row in self.entities],
            'link_status': [['header'] * 3] + [['title' if donor else 'unlinked', 'unlinked', 'unlinked']] * 4,
            'col_type_perfect': ['', '', ''],
        }

    def sibling_inferences(self, tables, threshold=0.75):
        return refine_sibling_composer_types(
            tables, label_candidates=lambda value: self.names.get(value, ()), types=lambda item: self.types.get(item, ()),
            ancestors=lambda kind, _: self.parents.get(kind, set()), film_composers=lambda film: self.credits.get(film, ()),
            occupations=lambda item: self.occupations.get(item, ()), direct_evidence={'title', 'redirect'},
            row_threshold=lambda _: threshold,
        )

    def test_sibling_join_uses_film_and_year_without_composer_or_input_mutation(self):
        target = self.sibling_table()
        target['col_type_perfect'][2] = 'Q5'
        source = self.sibling_table(donor=True)
        tables = [('target', target), ('donor', source)]
        original = deepcopy(tables)
        self.assertEqual(self.sibling_inferences(tables), [('target', 2, (COMPOSER_TYPE, 1))])
        self.assertEqual(tables, original)

    def test_sibling_join_requires_exact_roles_and_independent_donor(self):
        target = self.sibling_table()
        donor = self.sibling_table(donor=True, headings=('Film', 'Year', 'Composer'))
        self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor)]), [])
        self.assertEqual(self.sibling_inferences([('target', target)]), [])

    def test_sibling_join_blocks_a_conflicting_donor_even_when_remaining_rows_agree(self):
        target = self.sibling_table()
        donor = self.sibling_table(donor=True)
        other = self.sibling_table(donor=True)
        other['entity'][4][0] = 'Q10'
        self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor), ('other', other)]), [])
        other['entity'][4][0] = donor['entity'][4][0]
        self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor), ('other', other)]),
                         [('target', 2, (COMPOSER_TYPE, 1))])

    def test_sibling_join_cannot_replace_an_explicit_link_or_an_inferred_film(self):
        target = self.sibling_table()
        donor = self.sibling_table(donor=True)
        target['link'][4][0] = 'Other_work'
        self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor)]), [])
        target['link'][4][0] = ''
        target['entity'][4][0] = 'Q13'
        target['link_status'][4] = ['row_p179', 'unlinked', 'unlinked']
        self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor)]), [])

    def test_sibling_join_demands_exact_year_and_soundtrack_suffix(self):
        donor = self.sibling_table(donor=True)
        target = self.sibling_table()
        target['text'][3][1] = '1960'
        self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor)]), [])
        target['text'][3][1] = '1962'
        target['text'][3][0] = 'Work C (album)'
        self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor)]), [])

    def test_sibling_join_keeps_composer_role_veto(self):
        donor = self.sibling_table(donor=True)
        for credit in ('Q23', 'Q24'):
            with self.subTest(credit=credit):
                target = self.sibling_table()
                target['entity'][4][2] = credit
                self.assertEqual(self.sibling_inferences([('target', target), ('donor', donor)]), [])


if __name__ == '__main__':
    unittest.main()
