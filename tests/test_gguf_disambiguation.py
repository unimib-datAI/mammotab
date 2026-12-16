"""The optional verifier must not turn a candidate list into a forced choice."""

from itertools import permutations
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

from utilities.disambiguation import ColumnEvidence, LocalDisambiguator
from utilities.wikidata_annotations import PredicateAnnotator


class DisambiguationTests(unittest.TestCase):
    def setUp(self):
        self.items = {
            "Q1": ("Delta", "ice hockey player"),
            "Q2": ("Delta", "music composer"),
            "Q3": ("Delta", "baseball player"),
            "Q4": ("Able", "Canadian hockey player"),
            "Q5": ("Baker", "Swedish hockey player"),
            "Q20": ("hockey", "sport"),
        }
        self.sport = {"Q1": ("Q20",), "Q3": ("Q30",), "Q4": ("Q20",), "Q5": ("Q20",)}
        self.role = {}
        index = Mock()
        index.describe.side_effect = lambda q, lang: self.items[q]
        index.names.side_effect = lambda q, lang: [self.items[q][0]]
        index.sports.side_effect = lambda q: self.sport.get(q, ())
        index.occupations.side_effect = lambda q: self.role.get(q, ())
        self.index = index
        runtime = Mock()
        with patch.dict(sys.modules, {"llama_cpp": runtime}):
            self.resolver = LocalDisambiguator(Path(__file__), index, "en", 0)
        self.addCleanup(self.resolver.__exit__, None, None, None)
        self.model = runtime.Llama.return_value
        self.model.tokenize.return_value = [1]
        self.reply("YES")
        self.examples = ["Able (Q4)", "Baker (Q5)"]

    def reply(self, answer):
        self.model.create_chat_completion.return_value = {"choices": [{"message": {"content": answer}}]}

    def choose(self, options=("Q1", "Q2", "Q3"), heading="Name", examples=None):
        return self.resolver.choose(options, "Delta", heading, "", self.examples if examples is None else examples)

    def test_all_permutations_use_the_same_blind_proposal(self):
        for order in permutations(("Q1", "Q2", "Q3")):
            self.assertEqual(self.choose(order), "Q1")
        calls = self.model.create_chat_completion.call_args_list
        self.assertEqual(len(calls), 6)
        self.assertTrue(all(c.kwargs["messages"] == calls[0].kwargs["messages"] for c in calls))
        payload = calls[0].kwargs["messages"][1]["content"]
        self.assertEqual(json.loads(payload)["proposed"], "ice hockey player")
        self.assertNotRegex(payload, r"Q[0-9]+|composer|baseball")

    def test_column_evidence_resolves_without_loading_or_calling_a_model(self):
        with patch.dict(sys.modules, {"llama_cpp": None}):
            rules = ColumnEvidence(self.index)
            for order in permutations(("Q1", "Q2", "Q3")):
                self.assertEqual(rules.choose(order, "Delta", "Name", "", self.examples), "Q1")
                self.assertEqual(rules.choose(order, "Delta", "Name", "", []), "")
            self.assertEqual(rules.choose(("Q1", "Q1"), "Delta", "Name", "", self.examples), "")
        self.model.create_chat_completion.assert_not_called()

    def test_incompatible_list_abstains_without_inference(self):
        self.assertEqual(self.choose(("Q2", "Q3")), "")
        self.model.create_chat_completion.assert_not_called()

    def test_missing_and_repeated_examples_do_not_create_consensus(self):
        for context in ([], self.examples[:1], [self.examples[0]] * 4):
            self.assertEqual(self.choose(examples=context), "")
        self.model.create_chat_completion.assert_not_called()

    def test_majority_counts_distinct_examples(self):
        self.sport["Q3"] = ("Q30",)
        self.assertEqual(self.choose(examples=self.examples + ["Other (Q3)"] * 2), "Q1")

    def test_tied_sports_abstain(self):
        self.sport["Q3"] = ("Q20",)
        self.assertEqual(self.choose(), "")

    def test_indistinguishable_descriptions_abstain(self):
        self.items["Q2"] = ("Delta", "Ice hockey player")
        self.assertEqual(self.choose(("Q1", "Q2")), "")
        self.model.create_chat_completion.assert_not_called()

    def test_occupation_and_sport_disagree(self):
        self.role.update(Q2=("Q40",), Q4=("Q40",), Q5=("Q40",))
        self.assertEqual(self.choose(), "")

    def test_standard_in_heading_must_match_an_entire_token(self):
        self.items["Q2"] = ("Delta", "ICN conservation category")
        self.items["Q3"] = ("Delta", "AICN conservation category")
        self.assertEqual(self.choose(heading="ICN category", examples=[]), "Q2")
        self.assertEqual(self.choose(heading="Category", examples=[]), "")

    def test_name_or_no_description_is_insufficient(self):
        self.items["Q1"] = ("Other", "ice hockey player")
        self.items["Q2"] = ("Delta", "")
        self.assertEqual(self.choose(), "")
        self.assertEqual(self.choose(examples=[]), "")

    def test_occupation_alone_is_insufficient_when_descriptions_disagree(self):
        self.items.update(Q1=("Delta", "theologian"), Q40=("writer", "occupation"),
                          Q4=("Able", "artist"), Q5=("Baker", "novelist"))
        self.sport.clear()
        self.role.update(Q1=("Q40",), Q4=("Q40",), Q5=("Q40",))
        self.assertEqual(self.choose(), "")
        self.model.create_chat_completion.assert_not_called()

    def test_occupation_confirmed_by_multiple_descriptions(self):
        self.items.update(Q1=("Delta", "theatre director"), Q40=("director", "occupation"),
                          Q4=("Able", "film director"), Q5=("Baker", "Irish director"))
        self.sport.clear()
        self.role.update(Q1=("Q40",), Q4=("Q40",), Q5=("Q40",))
        self.assertEqual(self.choose(), "Q1")

    def test_missing_sport_claim_cannot_break_a_tie(self):
        self.items["Q2"] = ("Delta", "another hockey player")
        self.assertEqual(self.choose(), "")
        self.model.create_chat_completion.assert_not_called()

    def test_verifier_can_veto_and_malformed_text_never_assigns(self):
        for answer in ("NO", "NONE", "yes", "Q1", "", "YES NO", None):
            self.reply(answer)
            self.assertEqual(self.choose(), "")

    def test_long_prompt_and_invalid_candidate_sets(self):
        for choices in ((), ("Q1",), ("P1", "Q2"), ("Q1", "Q1"), tuple(f"Q{i}" for i in range(1, 14))):
            self.assertEqual(self.choose(choices), "")
        self.model.tokenize.return_value = range(3601)
        self.assertEqual(self.choose(), "")
        self.model.create_chat_completion.assert_not_called()

    def test_model_choices_cannot_supply_or_dilute_a_property_vote(self):
        index = Mock()
        index.predicates.side_effect = lambda a, b: ("P1",) if (a, b) in {("Q1","Q2"), ("Q3","Q4")} else ()
        ann = PredicateAnnotator(index)
        for status in ("llm", "column_evidence"):
            t = {"entity": [["Q1", "Q2"], ["Q3", "Q4"], ["Q5", "Q6"], ["Q7", "Q8"]],
                 "link_status": [["title", "title"], ["title", "title"], ["title", status], [status, "title"]]}
            self.assertEqual(ann.annotate_table(t), {(0, 1): "P1"})
            t["link_status"][1][0] = status
            self.assertEqual(ann.annotate_table(t), {})
