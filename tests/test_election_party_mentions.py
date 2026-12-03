import unittest

from utilities.election_party_mentions import ELECTION_PARTY_STATUS, election_party_mentions
from utilities.template_link_repairs import PARTY_COLOR, template_link_repair
from utilities.wikidata_annotations import PredicateAnnotator


SOURCE = "1987 South African general election"
HEADER = [
    ["Constituency", "1981 result", "1987 winning party", "1987 winning party"],
    ["Constituency", "1981 result", "Party", "Votes"],
]
TITLES = {
    "National Party (South Africa)": "Q740718",
    "Progressive Federal Party": "Q2096864",
    "New Republic Party (South Africa)": "Q7011169",
    "Independent politician": "Q327591",
}
LABELS = [
    ["District A", "PFP", "NP", "15"],
    ["District B", "NRP", "PFP", "18"],
    ["District C", "NP", "NRP", "22"],
]
LINKS = [
    ["", "Progressive_Federal_Party", "{{party_color|National_Party_(South_Africa)}}", ""],
    ["", "New_Republic_Party_(South_Africa)", "{{party_color|Progressive_Federal_Party}}", ""],
    ["", "National_Party_(South_Africa)", "{{party_color|New_Republic_Party_(South_Africa)}}", ""],
]


class ElectionPartyMentionTests(unittest.TestCase):
    def selected(self, labels=LABELS, links=LINKS, header=HEADER, title=SOURCE):
        return election_party_mentions(header, title, labels, links, canonical_party=lambda link: TITLES.get(link, ""))

    def test_exact_named_parties_reuse_the_already_linked_abbreviations(self):
        self.assertEqual(self.selected(), {(0, 2): "Q740718", (1, 2): "Q2096864", (2, 2): "Q7011169"})

    def test_conflicting_or_unverified_earlier_aliases_are_insufficient(self):
        ambiguity = ["District D", "NP", "PFP", "11"]
        added = ["", "New_Republic_Party_(South_Africa)", LINKS[1][2], ""]
        result = self.selected([*LABELS, ambiguity], [*LINKS, added])
        self.assertNotIn((0, 2), result)
        unsupported = [LINKS[0], LINKS[1], ["", "National_Party_(South_Africa)#History", LINKS[2][2], ""]]
        self.assertNotIn((0, 2), self.selected(links=unsupported))

    def test_independent_invalid_color_mismatched_label_and_other_roles_keep_original_policy(self):
        cases = (
            ("IND", "Independent_politician", "{{party_color|Independent_politician}}"),
            ("RED", "National_Party_(South_Africa)", "{{party_color|Red}}"),
            ("PFP", "Progressive_Federal_Party", "{{party_color|National_Party_(South_Africa)}}"),
            ("XX", "National_Party_(South_Africa)", "{{party_color|National_Party_(South_Africa)}}"),
        )
        for label, earlier, current in cases:
            with self.subTest(label=label, current=current):
                self.assertEqual(self.selected([["A", label, label, "15"]], [["", earlier, current, ""]]), {})
        self.assertEqual(self.selected(header=[HEADER[0], ["Constituency", "1981 result", "Color", "Votes"]]), {})
        self.assertEqual(self.selected(title="1989 South African general election"), {})
        self.assertEqual(template_link_repair(LINKS[0][2], "NP", "Color").kind, PARTY_COLOR)
        self.assertIsNone(template_link_repair("{{party_color|Red}}", "RED", "Party"))

    def test_party_color_inferences_cannot_vote_for_column_predicates(self):
        class Index:
            def predicates(self, subject, target):
                return ("P102",) if (subject, target) in {("Q1", "Q740718"), ("Q2", "Q2096864")} else ()

        table = {
            "header": [["Candidate", "Party"]],
            "stats": {"party_color_inferences": 2},
            "entity": [["", ""], ["Q1", "Q740718"], ["Q2", "Q2096864"]],
            "link_status": [["header", "header"], ["title", ELECTION_PARTY_STATUS], ["title", ELECTION_PARTY_STATUS]],
        }
        annotator = PredicateAnnotator(Index())
        self.assertEqual(annotator.annotate_table(table, wiki="enwiki"), {})
        table["stats"] = {}
        table["link_status"][1:] = [["title", "title"], ["title", "title"]]
        self.assertEqual(annotator.annotate_table(table, wiki="enwiki"), {(0, 1): "P102"})
