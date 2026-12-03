import unittest

from utilities.jurisdiction_topic_mentions import (
    ECONOMY_COUNTRY_STATUS,
    ELECTION_STATE_STATUS,
    jurisdiction_topic_item,
)


class JurisdictionTopicMentionTests(unittest.TestCase):
    def setUp(self):
        self.names = {
            "Louisiana": "Q1588", "Pennsylvania": "Q1400", "Bulgaria": "Q219",
            "Bahamas": "Q778", "the Bahamas": "Q778", "Georgia": "Q230",
        }
        self.types = {
            "Q19867995": ("Q15261477",), "Q1902334": ("Q6456916",),
            "Q535370": ("Q6456916",), "Q1588": ("Q35657",),
            "Q1400": ("Q35657",), "Q219": ("Q6256",), "Q778": ("Q6256",),
            "Q230": ("Q6256",), "Q1428": ("Q35657",),
        }
        self.countries = {"Q1902334": ("Q219",), "Q535370": ("Q778",)}
        self.jurisdictions = {"Q19867995": ("Q1588",)}

    def match(self, header, text, link, item, *, terminal=None, exists=True):
        return jurisdiction_topic_item(
            header, text, link, item, resolve_topic=lambda title: (terminal or title, exists),
            canonical_place=lambda title: self.names.get(title, ""),
            types=lambda qid: self.types.get(qid, ()),
            countries=lambda qid: self.countries.get(qid, ()),
            jurisdictions=lambda qid: self.jurisdictions.get(qid, ()),
        )

    def test_exact_state_role_and_election_jurisdiction(self):
        election = "1865_Louisiana_gubernatorial_election"
        self.assertEqual(self.match("State", "Louisiana", election, "Q19867995"),
                         ("Q1588", ELECTION_STATE_STATUS))
        self.assertIsNone(self.match("Election", "Louisiana", election, "Q19867995"))
        self.assertIsNone(self.match("State", "1865 Louisiana gubernatorial election", election, "Q19867995"))
        self.assertIsNone(self.match("State", "Pennsylvania", election, "Q19867995"))
        self.assertIsNone(self.match("State", "Louisiana", election + "#Results", "Q19867995"))
        self.assertIsNone(self.match("State", "Louisiana", election, "Q19867995",
                                     terminal="1865 Louisiana gubernatorial election results"))
        self.assertIsNone(self.match("State", "Louisiana", election, "Q19867995", exists=False))

    def test_exact_country_role_and_country_claim(self):
        self.assertEqual(self.match("Country", "Bulgaria", "Economy_of_Bulgaria", "Q1902334"),
                         ("Q219", ECONOMY_COUNTRY_STATUS))
        self.assertEqual(self.match("Country", "Bahamas", ":Economy_of_the_Bahamas", "Q535370",
                                    terminal="Economy of Bahamas"),
                         ("Q778", ECONOMY_COUNTRY_STATUS))
        self.assertIsNone(self.match("Economy", "Bulgaria", "Economy_of_Bulgaria", "Q1902334"))
        self.assertIsNone(self.match("Country", "Economy of Bulgaria", "Economy_of_Bulgaria", "Q1902334"))
        self.assertIsNone(self.match("Country", "Bulgaria", "Economy_of_Bulgaria", "Q1902334",
                                     terminal="Economy of the Bahamas"))

    def test_exact_state_qualifier_resolves_a_country_homonym_in_a_special_election(self):
        self.names["Georgia (U.S. state)"] = "Q1428"
        self.jurisdictions["Q19867995"] = ("Q1428",)
        election = "1865_Georgia_gubernatorial_special_election"
        self.assertEqual(self.match("State", "Georgia", election, "Q19867995",
                                    terminal="1865 Georgia gubernatorial election"),
                         ("Q1428", ELECTION_STATE_STATUS))
        self.names["Georgia (state)"] = "Q1400"
        self.assertIsNone(self.match("State", "Georgia", election, "Q19867995"))

    def test_rejects_an_ambiguous_claim_or_an_uncorroborated_type(self):
        election = "1865_Louisiana_gubernatorial_election"
        self.jurisdictions["Q19867995"] = ("Q1588", "Q1400")
        self.assertIsNone(self.match("State", "Louisiana", election, "Q19867995"))
        self.jurisdictions["Q19867995"] = ("Q1588",)
        self.types["Q19867995"] = ("Q1139665",)
        self.assertIsNone(self.match("State", "Louisiana", election, "Q19867995"))
        self.types["Q19867995"] = ("Q15261477",)
        self.types["Q1588"] = ("Q6256",)
        self.assertIsNone(self.match("State", "Louisiana", election, "Q19867995"))
        self.jurisdictions["Q19867995"] = ("Q1428",)
        self.assertIsNone(self.match("State", "Georgia", "1865_Georgia_gubernatorial_election", "Q19867995"))

    def test_rejects_conflicting_article_and_bare_names(self):
        self.names["the Bahamas"] = "Q219"
        self.assertIsNone(self.match("Country", "Bahamas", "Economy_of_the_Bahamas", "Q535370"))


if __name__ == "__main__":
    unittest.main()
