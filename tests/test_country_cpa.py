import unittest

from utilities.wikidata_annotations import PredicateAnnotator


class CountryIndex:
    def __init__(self, distinct_support=()):
        self.support = {("Q145", "Q145"), ("Q38", "Q38"), *distinct_support}

    def predicates(self, subject, target):
        if (subject, target) in self.support:
            return ("P17",)
        return ()


class CountryCPATests(unittest.TestCase):
    rows = (("Q145", "Q145"), ("Q38", "Q38"), ("Q212", "Q159"))
    header = [[" Country ", "COUNTRY"]]

    def test_self_only_country_support_is_insufficient_even_with_distinct_rows(self):
        annotator = PredicateAnnotator(CountryIndex())
        self.assertEqual(annotator.annotate(self.rows, wiki="enwiki", header=self.header), {})

    def test_distinct_country_support_is_checked_in_each_direction(self):
        rows = (*self.rows[:2], ("Q1", "Q2"))
        for supporting_pair, expected in (
            (("Q1", "Q2"), {(0, 1): "P17"}),
            (("Q2", "Q1"), {(1, 0): "P17"}),
        ):
            with self.subTest(supporting_pair=supporting_pair):
                annotator = PredicateAnnotator(CountryIndex([supporting_pair]))
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=self.header), expected)

    def test_geography_and_non_country_final_headings_retain_p17(self):
        expected = {(0, 1): "P17", (1, 0): "P17"}
        annotator = PredicateAnnotator(CountryIndex())
        for header in (
            [["City", "Country"]],
            [["Country", "State"]],
            [["Subnational division", "Country"]],
            [["Country of origin", "Country"]],
            [self.header[0], ["", "Country"]],
        ):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(self.rows, wiki="enwiki", header=header), expected)
        self.assertEqual(annotator.annotate(self.rows, wiki="itwiki", header=self.header), expected)
