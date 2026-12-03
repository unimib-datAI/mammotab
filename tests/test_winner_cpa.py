import unittest

from utilities.wikidata_annotations import PredicateAnnotator


HEADER = ["Result", "Year", "Tournament", "Opponent", "Score"]
ROWS = [
    ["Loss", "1998", "Wimbledon", "Pete Sampras", "7–6, 6–7, 4–6, 6–3, 2–6"],
    ["Loss", "1994", "Wimbledon", "Pete Sampras", "6–7, 6–7, 0–6"],
    ["Win", "2001", "Wimbledon", "Patrick Rafter", "6–3, 3–6, 6–3, 2–6, 9–7"],
]
ENTITIES = [
    ["", "Q10", "", "Q20", ""],
    ["", "Q11", "", "Q20", ""],
    ["", "Q12", "", "Q21", ""],
]


class FinalIndex:
    def __init__(self, winners=(("Q10", "Q20"), ("Q11", "Q20"))):
        self.winners = set(winners)

    def predicates(self, subject, target):
        return ("P1346",) if (subject, target) in self.winners else ()

    def title(self, wiki, title):
        return {
            "Goran Ivanišević": ("Q1",),
            "Tennis finals": ("Q2",),
        }.get(title, ()) if wiki == "enwiki" else ()

    def types(self, item):
        return ("Q5",) if item == "Q1" else ()


class WinnerCPATests(unittest.TestCase):
    def test_mixed_personal_finals_veto_opponent_but_keep_explicit_winner(self):
        study = {
            "source": {"wiki": "enwiki", "title": "Goran Ivanišević career statistics"},
            "header": [HEADER],
            "text": [HEADER, *ROWS],
            "entity": [[""] * len(HEADER), *ENTITIES],
        }
        annotator = PredicateAnnotator(FinalIndex())
        self.assertEqual(annotator.annotate_table(study), {})

        explicit_winner = ["Result", "Year", "Tournament", "Winner", "Score"]
        study["header"] = [explicit_winner]
        self.assertEqual(annotator.annotate_table(study), {(1, 3): "P1346"})

    def test_keeps_the_winner_when_every_opponent_won(self):
        annotator = PredicateAnnotator(FinalIndex())
        self.assertEqual(annotator.annotate(ENTITIES[:2], header=[HEADER], wiki="enwiki",
                                            text_rows=ROWS[:2], source_title="Goran Ivanišević"),
                         {(1, 3): "P1346"})

    def test_does_not_assume_whose_result_is_reported_in_an_edition_list(self):
        annotator = PredicateAnnotator(FinalIndex())
        self.assertEqual(annotator.annotate(ENTITIES, header=[HEADER], wiki="enwiki",
                                            text_rows=ROWS, source_title="Tennis finals"),
                         {(1, 3): "P1346"})
        self.assertEqual(annotator.annotate(ENTITIES, header=[HEADER], wiki="itwiki",
                                            text_rows=ROWS, source_title="Goran Ivanišević"),
                         {(1, 3): "P1346"})
        entrants = ["Result", "Year", "Player", "Opponent", "Score"]
        self.assertEqual(annotator.annotate(ENTITIES, header=[entrants], wiki="enwiki",
                                            text_rows=ROWS, source_title="Goran Ivanišević"),
                         {(1, 3): "P1346"})

    def test_factual_win_edge_or_unproved_losses_prevent_a_veto(self):
        annotator = PredicateAnnotator(FinalIndex(winners=(("Q10", "Q20"), ("Q11", "Q20"), ("Q12", "Q21"))))
        self.assertEqual(annotator.annotate(ENTITIES, header=[HEADER], wiki="enwiki",
                                            text_rows=ROWS, source_title="Goran Ivanišević"),
                         {(1, 3): "P1346"})
        one_known_loss = [ROWS[0], ["", *ROWS[1][1:]], ROWS[2]]
        annotator = PredicateAnnotator(FinalIndex())
        self.assertEqual(annotator.annotate(ENTITIES, header=[HEADER], wiki="enwiki",
                                            text_rows=one_known_loss, source_title="Goran Ivanišević"),
                         {(1, 3): "P1346"})
