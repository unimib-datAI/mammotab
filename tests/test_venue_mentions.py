import unittest

from utilities.venue_mentions import CITY_STATUS, VENUE_STATUS, infer_venue_mentions


def direct(text, link, item):
    return text, link, item, "title"


def plain(text):
    return text, "", "", "unlinked"


class VenueMentionTests(unittest.TestCase):
    def setUp(self):
        self.canonical = {"Milan": "Q490", "San Siro": "Q133566", "Estádio da Luz": "Q7875112"}
        self.venues = {"Q1543": ("Q133566",), "Q631": ("Q133566",), "Q131499": ("Q7875112",)}
        self.territories = {"Q133566": ("Q490",)}
        self.milan = direct("Milan", "A.C._Milan", "Q1543")
        self.inter = direct("Internazionale", "Inter_Milan", "Q631")
        self.city = direct("Milan", "Milan", "Q490")
        self.stadium = direct("San Siro", "San_Siro", "Q133566")

    def infer(self, rows, title="2019–20 Serie A", headings=("Team", "Home city", "Stadium")):
        text, links, entities, statuses = [], [], [], []
        for row in rows:
            labels, targets, items, methods = map(list, zip(*row))
            text.append(labels)
            links.append(targets)
            entities.append(items)
            statuses.append(methods)
        table = {"source": {"title": title}, "header": [headings], "text": [headings] + text,
                 "link": [[""] * len(headings)] + links}
        return list(infer_venue_mentions(table, entities, statuses, canonical_item=lambda name: self.canonical.get(name, ""),
                                         home_venues=lambda item: self.venues.get(item, ()),
                                         territories=lambda item: self.territories.get(item, ()),
                                         direct_evidence={"title", "redirect", "wikidata"}))

    def test_recovers_venue_and_city_from_same_row_facts_and_other_club_links(self):
        source = [(self.inter, self.city, self.stadium), (self.milan, plain("Milan"), plain("San Siro"))]
        self.assertEqual(self.infer(source), [(1, 2, "Q133566", VENUE_STATUS), (1, 1, "Q490", CITY_STATUS)])
        source[1] = self.milan, plain("Milan"), self.stadium
        self.assertEqual(self.infer(source), [(1, 1, "Q490", CITY_STATUS)])

    def test_city_requires_direct_territory_and_its_own_source_anchor(self):
        source = [(self.inter, plain("Milan"), self.stadium), (self.milan, plain("Milan"), plain("San Siro"))]
        self.assertEqual(self.infer(source), [(1, 2, "Q133566", VENUE_STATUS)])
        source[0] = self.inter, self.city, self.stadium
        self.territories["Q133566"] = ("Q490", "Q18288155")
        self.assertEqual(self.infer(source), [(1, 2, "Q133566", VENUE_STATUS)])

    def test_other_club_source_anchor_is_required_and_conflicts_veto(self):
        target = self.milan, plain("Milan"), plain("San Siro")
        self.assertEqual(self.infer([target, (self.milan, self.city, self.stadium)]), [])
        self.assertEqual(self.infer([target, (self.inter, self.city, plain("San Siro"))]), [])
        for conflicting in (direct("San Siro", "San_Siro_(district)", "Q995714"),
                            ("San Siro", "Unknown_article", "", "unresolved"),
                            ("San Siro", "Ambiguous_article", "Q133566", "context")):
            with self.subTest(conflicting=conflicting):
                self.assertEqual(self.infer([target, (self.inter, self.city, self.stadium),
                                             (self.milan, self.city, conflicting)]), [])
                self.assertEqual(self.infer([target, (self.inter, self.city, self.stadium),
                                             (plain("Unlinked club"), self.city, conflicting)]), [])

    def test_historical_benfica_plain_name_does_not_get_successor_venue(self):
        benfica = direct("Benfica", "S.L._Benfica", "Q131499")
        old_ground = direct("Estádio da Luz", "Estádio_da_Luz_(1954)", "Q2736585")
        new_ground = direct("Estádio da Luz", "Estádio_da_Luz", "Q7875112")
        target = benfica, plain("Lisbon"), plain("Estádio da Luz")
        self.assertEqual(self.infer([target], title="2001–02 Primeira Liga"), [])
        self.assertEqual(self.infer([target, (self.inter, plain("Lisbon"), old_ground)], title="2001–02 Primeira Liga"), [])
        self.assertEqual(self.infer([target, (self.inter, plain("Lisbon"), old_ground), (self.milan, plain("Lisbon"), new_ground)],
                                    title="2001–02 Primeira Liga"), [])

    def test_requires_single_season_and_unambiguous_roles(self):
        source = [(self.inter, self.city, self.stadium), (self.milan, plain("Milan"), plain("San Siro"))]
        for title in ("List of Serie A stadiums", "2019–2025 Serie A", "2019–20 and 2020–21 Serie A"):
            with self.subTest(title=title):
                self.assertEqual(self.infer(source, title=title), [])
        self.assertEqual(self.infer(source, headings=("Team", "City", "City")), [])


if __name__ == "__main__":
    unittest.main()
