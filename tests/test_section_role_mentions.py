import unittest

from utilities.section_role_mentions import (
    basketball_guard_headings, basketball_guard_item, municipal_venue_item, soundtrack_album_uses_film_link,
)
from utilities.wikidata_annotations import PredicateAnnotator


class MunicipalVenueMentionTests(unittest.TestCase):
    def setUp(self):
        self.names = {"Q10854571": "Aqualand Moravia", "Q107363677": "Park Mirakulum"}
        self.types = {
            "Q965616": ("Q5153359",), "Q766465": ("Q5153359",),
            "Q10854571": ("Q740326",), "Q107363677": ("Q194195",),
            "Q1941188": ("Q61089180", "Q350895"),
        }
        self.locations = {
            "Q10854571": ("Q965616",), "Q107363677": ("Q1689745", "Q1941188"), "Q1941188": ("Q766465",),
        }
        self.parts = {"Q766465": ("Q1941188",)}

    def find(self, header, text, link, host):
        return municipal_venue_item(
            header, text, link, host, label_candidates=lambda _: self.names.keys(),
            label=self.names.__getitem__, types=lambda item: self.types.get(item, ()),
            territories=lambda item: self.locations.get(item, ()),
            municipal_parts=lambda item: self.parts.get(item, ()),
        )

    def test_exact_park_with_directly_confirmed_municipality(self):
        self.assertEqual(self.find("Destination", "Aqualand Moravia", "Pasohlávky#Sights", "Q965616"), "Q10854571")
        self.assertEqual(self.find("Location", "Aqualand Moravia", "Pasohlávky#Sights", "Q965616"), "")
        self.assertEqual(self.find("Destination", "Pasohlávky", "Pasohlávky#Sights", "Q965616"), "")
        self.assertEqual(self.find("Destination", "Aqualand Moravia", "Pasohlávky#History", "Q965616"), "")
        self.assertEqual(self.find("Destination", "Aqualand Moravia", "#Sights", "Q965616"), "")

    def test_rejects_mismatched_names_conflicting_territories_and_duplicates(self):
        self.assertEqual(self.find("Destination", "Park Mirakulum", "Milovice#Sights", "Q766465"), "")
        self.locations["Q10854571"] = ("Q965616", "Q213")
        self.assertEqual(self.find("Destination", "Aqualand Moravia", "Pasohlávky#Sights", "Q965616"), "")
        self.locations["Q10854571"] = ("Q965616",)
        self.names["Q99"] = "Aqualand Moravia"
        self.assertEqual(self.find("Destination", "Aqualand Moravia", "Pasohlávky#Sights", "Q965616"), "")

    def test_explicit_amusement_park_and_reciprocal_municipal_part(self):
        def find(text="Mirakulum amusement park"):
            return self.find("Destination", text, "Milovice#Sights", "Q766465")

        self.assertEqual(find(), "Q107363677")
        self.assertEqual(find("Mirkalum amusement park"), "")
        self.assertEqual(find("Mirakulum park"), "")
        self.parts.clear()
        self.assertEqual(find(), "")
        self.parts["Q766465"] = ("Q1941188",)
        self.locations["Q1941188"] = ("Q12345",)
        self.assertEqual(find(), "")
        self.locations["Q1941188"] = ("Q766465",)
        self.types["Q1941188"] = ("Q350895",)
        self.assertEqual(find(), "")
        self.types["Q1941188"] = ("Q61089180",)
        self.names["Q99"] = "Park Mirakulum"
        self.assertEqual(find(), "")


class SoundtrackAlbumMentionTests(unittest.TestCase):
    def check(self, header, text, link, kinds=("Q11424",)):
        return soundtrack_album_uses_film_link(header, text, link, "Q5276831", types=lambda _: kinds)

    def test_abstains_for_explicit_soundtrack_album_on_film_page(self):
        self.assertTrue(self.check("Film", "Diljale soundtrack album", "Diljale#Soundtrack"))
        self.assertTrue(self.check("Film", "Itihaas soundtrack album", "Itihaas_(1997_film)#Soundtrack"))
        self.assertTrue(self.check("Album", "Shastra soundtrack album", "Shastra_(film)#Soundtrack"))
        self.assertTrue(self.check("Film", "Manik Baashha soundtrack album", "Baashha#Music"))
        self.assertTrue(self.check("Film", "Mrityudata soundtrack album", "Mrityudata#Sountrack"))

    def test_preserves_film_credits_and_authored_album_titles(self):
        self.assertFalse(self.check("Film", "Diljale", "Diljale#Soundtrack"))
        self.assertFalse(self.check("Film", "Diljale soundtrack album", "Diljale#Release"))
        self.assertFalse(self.check("Director", "Diljale soundtrack album", "Diljale#Soundtrack"))
        self.assertFalse(self.check("Film", "The Bodyguard soundtrack album", "The_Bodyguard_(soundtrack)"))
        self.assertFalse(self.check("Album", "The Bodyguard soundtrack album", "The_Bodyguard#Soundtrack",
                                    ("Q4176708",)))
        self.assertFalse(self.check("Album", "The Bodyguard soundtrack album", "The_Bodyguard#Soundtrack",
                                    ("Q11424", "Q4176708")))
        self.assertFalse(self.check("Film", "Different soundtrack album", "Diljale#Soundtrack"))


class BasketballGuardMentionTests(unittest.TestCase):
    def check(self, header, text, link, *, candidates=("Q798373",), redirect=("Basketball positions", "Guards"),
              types=("Q1781513",), sports=("Q5372",)):
        return basketball_guard_item(
            header, text, link, exact_sitelinks=lambda _: candidates, section_redirect=lambda _: redirect,
            types=lambda _: types, sports=lambda _: sports,
        )

    def test_exact_position_code_keeps_the_authored_guard_item(self):
        for heading in ("Position", "Pos", "Pos."):
            self.assertEqual(self.check(heading, "G", "Guard_(basketball)"), "Q798373")

    def test_selects_position_heading_above_whole_row_group_label(self):
        headings = ("Name", "Height", "Position", "Class")
        group = ("Scholarship players",) * len(headings)
        self.assertEqual(basketball_guard_headings((headings, group)), ("name", "height", "position", "class"))
        self.assertEqual(basketball_guard_headings((headings, ("Name", "Height", "Class", "Number"))), ())
        self.assertEqual(basketball_guard_headings((headings, ("",) * len(headings))), ())

    def test_rejects_other_roles_codes_targets_and_missing_facts(self):
        self.assertEqual(self.check("Team", "G", "Guard_(basketball)"), "")
        self.assertEqual(self.check("Position", "PG", "Guard_(basketball)"), "")
        self.assertEqual(self.check("Position", "G", "Basketball_positions#Guards"), "")
        self.assertEqual(self.check("Position", "G", "Guard_(basketball)#List"), "")
        self.assertEqual(self.check("Position", "G", "Guard_(basketball)", redirect=None), "")
        self.assertEqual(self.check("Position", "G", "Guard_(basketball)", candidates=("Q798373", "Q123")), "")
        self.assertEqual(self.check("Position", "G", "Guard_(basketball)", types=()), "")
        self.assertEqual(self.check("Position", "G", "Guard_(basketball)", sports=("Q2736",)), "")

    def test_generic_guard_cells_do_not_displace_specific_position_cpa(self):
        class Index:
            def predicates(self, first, second):
                return ("P413",) if (first, second) in {("Q1", "Q21"), ("Q2", "Q22")} else ()

        table = {
            "header": [],
            "entity": [["Q1", "Q21"], ["Q2", "Q22"], ["Q3", "Q798373"], ["Q4", "Q798373"]],
            "link_status": [["title", "title"], ["title", "title"], ["title", "basketball_guard"],
                            ["title", "basketball_guard"]],
            "stats": {"basketball_guard_recoveries": 2},
        }
        annotator = PredicateAnnotator(Index())
        self.assertEqual(annotator.annotate_table(table), {(0, 1): "P413"})
        self.assertEqual(annotator.annotate(table["entity"]), {})


if __name__ == "__main__":
    unittest.main()
