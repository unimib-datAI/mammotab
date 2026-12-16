"""Regression cases for contextual, non-global identity repairs."""
from copy import deepcopy
import unittest
from unittest.mock import Mock

from utilities.identity_guards import apply_direct_identities, apply_identity_guards


def example(headings, rows, page=1, column=0, item="Q10", direct=(0,)):
    """Create aligned text, link, status, entity and type matrices."""
    width = len(headings)
    t = dict(source=dict(wiki="enwiki", page_id=page), header=[headings], text=[headings, *rows])
    for key in ("link", "entity", "link_status", "types"):
        t[key] = [[[] if key == "types" else "" for _ in headings] for _ in t["text"]]
    t["link_status"][0] = ["header"] * width
    for i, row in enumerate(rows, 1):
        t["entity"][i][column] = item
        t["types"][i][column] = ["Q5"]
        if i - 1 in direct:
            t["link"][i][column] = row[column].replace(" ", "_")
            t["link_status"][i][column] = "title"
        else:
            t["link_status"][i][column] = "column_repeat"
    return t


def author():
    return example(["Number", "Author"], [["# 800", "Rosalind Brett"], ["# 815", "Rosalind Brett"]],
                   page=42247451, column=1, item="Q7367221")


def genealogy():
    t = example(["Name", "Father"], [["A B", "John"], ["A B", "James"]])
    for i, q in enumerate(("Q11", "Q12"), 1):
        t["entity"][i][1] = q
        t["types"][i][1] = ["Q5"]
        t["link"][i][1] = t["text"][i][1]
        t["link_status"][i][1] = "title"
    return t


class IdentityTests(unittest.TestCase):
    def setUp(self):
        self.index = Mock()
        self.index.types.return_value = ("Q5",)
        self.index._objects.return_value = ("Q6625963",)

    def test_book_and_repeat_change_together_without_link_rewrites(self):
        t = author()
        before = deepcopy(t)
        self.assertEqual(apply_identity_guards(t, self.index),
                         [(0, 1, "Q7367221", "Q15430473"), (1, 1, "Q7367221", "Q15430473")])
        self.assertEqual([r[1] for r in t["link_status"]], ["header", "reviewed_link", "reviewed_unlinked"])
        self.assertEqual([r[1] for r in t["entity"]], ["", "Q15430473", "Q15430473"])
        self.assertEqual(apply_identity_guards(t, self.index), [])
        for key in ("link", "text", "header", "source"):
            self.assertEqual(t[key], before[key])

    def test_online_body_only_and_offset(self):
        t = author()
        t["entity"][2][1] = ""
        t["types"][2][1] = []
        t["link_status"][2][1] = "unlinked"
        body = [t[k][1:] for k in ("entity", "types", "link_status")]
        self.assertEqual(apply_direct_identities(t, self.index, *body), [(0, 1, "Q7367221", "Q15430473")])
        self.assertEqual(t["entity"][2][1], "")
        self.assertEqual(t["link_status"][1][1], "reviewed_link")

    def test_protect_swimmer_and_other_contexts(self):
        for key, value in (("source", {"wiki": "enwiki", "page_id": "30"}),
                           ("source", {"wiki": "dewiki", "page_id": "42247451"}),
                           ("header", [["Number", "Swimmer"]]),
                           ("header", [["Book", "Author"]])):
            t = author()
            t[key] = value
            before = deepcopy(t)
            self.assertEqual(apply_identity_guards(t, self.index), [])
            self.assertEqual(t, before)

    def test_require_the_original_label_item_link_and_evidence(self):
        for field, column, value in (("text", 0, "# 9999"), ("text", 1, "R. Brett"),
                                     ("entity", 1, "Q987"), ("link", 1, "Rosalind_Brett#Biography"),
                                     ("types", 1, ["Q900"]), ("link_status", 1, "reviewed_link")):
            t = author()
            t[field][1][column] = value
            self.assertEqual(apply_identity_guards(t, self.index), [(1, 1, "Q7367221", "Q15430473")])
            self.assertEqual(t[field][1][column], value)

    def test_missing_type_or_unverified_occupation_causes_abstention(self):
        for types, occupation in (((), ("Q6625963",)), (("Q5",), ("Q42",))):
            self.index.types.return_value = types
            self.index._objects.return_value = occupation
            t = author()
            self.assertEqual(apply_identity_guards(t, self.index),
                             [(0, 1, "Q7367221", ""), (1, 1, "Q7367221", "")])
            self.assertEqual([r[1] for r in t["link_status"]], ["header", "unresolved", "unlinked"])
            self.assertEqual([r[1] for r in t["types"]], [[], [], []])

    def test_hockey_context_checks_the_season_and_team(self):
        for year, team, n in (("1995-96*", "Maine", 1), ("2023-24", "Maine", 0), ("1995-96*", "Team", 0)):
            t = example(["Player", "Team"], [["Tim Lovell", team]], page="40307615", item="Q130425064")
            t["header"].insert(0, [year] * 2)
            for k in ("link", "link_status", "types", "entity", "text"):
                t[k].insert(0, deepcopy(t[k][0]))
            self.assertEqual(len(apply_identity_guards(t, self.index)), n)
            self.assertEqual(t["entity"][-1][0], "" if n else "Q130425064")

    def test_namesake_in_japan_needs_script_and_year(self):
        self.index._objects.return_value = ("Q2305987",)
        t = example(["Name", "Nihongo", "birth and death"],
                    [["Shigeru Ban", "坂茂", "1957 -"], ["Shigeru Ban", "播繁", "1938 -"],
                     ["Shigeru Ban", "播繁", "1957 -"], ["Shigeru Ban", "Unknown", "1938 -"]],
                    page="11389280", item="Q526725")
        self.assertEqual(apply_identity_guards(t, self.index),
                         [(1, 0, "Q526725", "Q11498752"), (3, 0, "Q526725", "")])

    def test_no_transfer_to_another_century(self):
        t = example(["Name", "Birth"], [["A B", "c. 1460"], ["A B", "1962"], ["A B", "1470"],
                                        ["A B", "1471"], ["A B", "?"], ["A B", "19250"]])
        self.assertEqual(apply_identity_guards(t, self.index), [(1, 0, "Q10", ""), (3, 0, "Q10", "")])
        self.assertEqual(t["entity"][1][0], "Q10")
        self.assertEqual(t["types"][2][0], [])
        self.assertEqual(t["link_status"][2][0], "unlinked")

    def test_ambiguous_donors_or_unrelated_date_do_not_veto(self):
        for field, dates in (("Birth", ("1814", "1962")), ("Birth", ("1814", "?")),
                             ("Election year", ("1814", "1845"))):
            t = example(["Name", field], [["A B", dates[0]], ["A B", "1962"], ["A B", dates[1]]],
                        direct=(0, 2))
            self.assertEqual(apply_identity_guards(t, self.index), [])

    def test_single_paternal_claim_disagrees_with_recipient(self):
        t = genealogy()
        self.index._objects.return_value = ("Q11",)
        self.assertEqual(apply_identity_guards(t, self.index), [(1, 0, "Q10", "")])
        self.index._objects.assert_called_once_with("Q10", 22)
        self.assertEqual(t["entity"][2], ["", "Q12"])

    def test_uncertain_father_cannot_override_a_name(self):
        for claims, status in (((), "title"), (("Q11", "Q12"), "title"), (("Q12",), "title"),
                               (("Q11",), "column_repeat")):
            t = genealogy()
            self.index._objects.return_value = claims
            t["link_status"][2][1] = status
            self.assertEqual(apply_identity_guards(t, self.index), [])

    def test_foreign_table_and_non_person_are_not_rewritten(self):
        for wiki, types in (("frwiki", ["Q5"]), ("enwiki", ["Q42"])):
            t = genealogy()
            self.index._objects.return_value = ("Q11",)
            t["source"]["wiki"] = wiki
            t["types"][2][0] = types
            self.assertEqual(apply_identity_guards(t, self.index), [])
