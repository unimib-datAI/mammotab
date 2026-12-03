"""Check repeated film mentions, title ambiguity and real index lookups."""

from pathlib import Path
import tempfile
import unittest

from test_offline_index import item, statement, write_snapshot
from utilities.film_mentions import FILM_STATUS, infer_film_mentions
from utilities.wikidata_index import WikidataIndex, build_index


class FilmMentionTests(unittest.TestCase):
    def setUp(self):
        series = ("Q2484680", "Q26451486")
        self.series = {"Q106440": series, "Q102754": series, "Q151904": series, "Q591272": ("Q2484680",)}
        self.candidates = {"Goldfinger": ("Q106440", "Q1777426"), "Casino Royale": ("Q151904", "Q591272")}
        self.linked = [
            ("Goldfinger", "Goldfinger_(film)", "Q106440", "title"),
            ("Dr. No", "Dr._No_(film)", "Q102754", "title"),
            ("Casino Royale", "Casino_Royale_(2006_film)", "Q151904", "title"),
        ]

    def infer(self, rows, heading="Film"):
        labels, links, entities, statuses = zip(*rows)
        table = {"header": [[heading]], "text": [[heading]] + [[value] for value in labels],
                 "link": [[""]] + [[value] for value in links]}
        return list(infer_film_mentions(
            table, [[value] for value in entities], [[value] for value in statuses],
            exact_title_candidates=lambda label: self.candidates.get(label, ()), series=self.series.get,
            is_film=lambda qid: qid in self.series, direct_evidence={"title", "redirect", "section"},
        ))

    def test_exact_film_repeat_recovers_despite_nonfilm_same_name(self):
        rows = [*self.linked, ("Goldfinger", "", "", "unlinked"), ("New title", "", "", "unlinked")]
        self.assertEqual(self.infer(rows), [(3, 0, "Q106440", FILM_STATUS)])
        self.assertEqual(self.infer(rows, heading="Title song"), [])

    def test_homonymous_film_is_vetoed_even_if_only_one_is_in_official_series(self):
        rows = [*self.linked, ("Casino Royale", "", "", "unlinked")]
        self.assertEqual(self.infer(rows), [])

    def test_requires_shared_film_series_and_three_distinct_direct_films(self):
        target = ("Goldfinger", "", "", "unlinked")
        self.assertEqual(self.infer([self.linked[0]] * 3 + [target]), [])
        self.series["Q151904"] = ("Q2484680",)
        self.assertEqual(self.infer([*self.linked, target]), [])
        self.series["Q151904"] = ()
        self.assertEqual(self.infer([*self.linked, target]), [])

    def test_same_label_unresolved_direct_link_blocks_plain_repeat(self):
        rows = [*self.linked, ("Goldfinger", "Goldfinger", "", "unresolved"),
                ("Goldfinger", "", "", "unlinked")]
        self.assertEqual(self.infer(rows), [])

    def test_never_overrides_existing_canonical_or_nil_annotations(self):
        rows = [*self.linked, ("Goldfinger", "", "Q1777426", "title"),
                ("Goldfinger", "Nonexistent_Work", "NIL", "nil")]
        self.assertEqual(self.infer(rows), [])

    def test_index_includes_exact_disambiguated_film_titles_with_no_english_label(self):
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "items.json.bz2"
            index_path = Path(temporary) / "items.sqlite"
            write_snapshot(source, [
                item("Q1", {"enwiki": "Casino Royale (2006 film)"}, {"P179": [statement("Q9")]}),
                item("Q2", {"enwiki": "Casino Royale (1967 film)"}),
                item("Q3", {"enwiki": "Casino Royale (novel)"}, labels={"en": "Casino Royale"}),
                item("Q4", {"enwiki": "Casino Royale (soundtrack)"}),
                item("Q5", {"enwiki": "Casino Royale: The Other Film"}),
            ])
            build_index(source, index_path, {"enwiki"})
            with WikidataIndex(index_path) as index:
                self.assertEqual(index.film_title_candidates("enwiki", "Casino Royale"), ("Q1", "Q2", "Q3"))
                self.assertEqual(index.part_of_series("Q1"), ("Q9",))


if __name__ == "__main__":
    unittest.main()
