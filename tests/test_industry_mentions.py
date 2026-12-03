import unittest

from utilities.industry_mentions import industry_mentions


class IndustryMentionTests(unittest.TestCase):
    def test_science_and_resources_use_the_matching_industry_claim(self):
        header = [["Rank", "Name", "Industry", "Revenue"], ["Rank", "Name", "Industry", "USD"]]
        texts = [
            ["1", "Samsung Electronics", "Electronics", "200"],
            ["2", "Foxconn", "Electronics", "190"],
            ["3", "BP", "Oil and gas", "180"],
            ["4", "TotalEnergies", "Oil and gas", "175"],
            ["5", "Glencore", "Commodities", "170"],
            ["6", "Trafigura", "Commodities", "165"],
        ]
        links = [
            ["", "Samsung_Electronics", "Electronics", ""],
            ["", "Foxconn", "Electronics", ""],
            ["", "BP", "Fossil_fuel", ""],
            ["", "TotalEnergies", "Oil_and_gas", ""],
            ["", "Glencore", "Commodity_market", ""],
            ["", "Trafigura", "Commodity_market", ""],
        ]
        table = {"header": header, "text": [*header, *texts], "link": [[""] * 4] * 2 + links}
        entities = [
            ["", "Q20718", "Q11650", ""],
            ["", "Q463094", "Q11650", ""],
            ["", "Q152057", "Q12748", ""],
            ["", "Q154037", "Q12748", ""],
            ["", "Q169339", "Q1341287", ""],
            ["", "Q687508", "Q1341287", ""],
        ]
        statuses = [["unlinked", "title", "title", "unlinked"]] * 6
        claims = {
            "Q20718": ("Q5358497",), "Q463094": ("Q11650", "Q5358497"),
            "Q152057": ("Q862571",), "Q154037": ("Q862571", "Q2151621"),
            "Q169339": ("Q1945600",), "Q687508": ("Q862571",),
        }
        types = {
            "Q11650": ("Q11862829", "Q2465832"), "Q12748": ("Q131700004", "Q140478661"),
            "Q1341287": ("Q29028649",),
            **dict.fromkeys(("Q5358497", "Q862571", "Q2151621", "Q1945600"), ("Q136653105",)),
        }
        names = {
            "Q5358497": ("electronics industry",), "Q862571": ("petroleum industry", "oil and gas industry"),
            "Q2151621": ("energy industry",), "Q1945600": ("mining industry",),
        }
        inferred = industry_mentions(table, entities, statuses, direct_evidence={"title", "redirect"},
                                     industries=claims.get, types=types.get, names=names.get)
        self.assertEqual(list(inferred), [(0, 2, "Q5358497"), (1, 2, "Q5358497"),
                                         (2, 2, "Q862571"), (3, 2, "Q862571")])

    def test_industry_override_requires_explicit_context_and_unique_evidence(self):
        matches = {"Q20": ("electronics industry",), "Q30": ("electronics (industry)",)}
        industry = ("Q136653105",)
        science = ("Q11862829",)
        controls = [
            (["Company", "Sector"], ["A", "Electronics"], ["Q10", "Q11"], science, ("Q20",), ["title", "title"]),
            (["Name", "Industry"], ["A", "Electronics"], ["Q10", "Q11"], science, ("Q20",), ["title", "title"]),
            (["Company", "Industry"], ["A", "Electronics"], ["Q10", "Q11"], science, ("Q20", "Q30"),
             ["title", "title"]),
            (["Company", "Industry"], ["A", "Electronics"], ["Q10", "Q11"], science, ("Q20",), ["label", "title"]),
            (["Company", "Industry"], ["A", "Electronics"], ["Q10", "Q11"], science, ("Q20",), ["title", "context"]),
            (["Company", "Industry"], ["A", "Electronics"], ["Q10", "Q11"], (), ("Q20",), ["title", "title"]),
            (["Company", "Industry"], ["A", "Electronics"], ["Q10", "Q11"], (*science, "Q8187769"), ("Q20",),
             ["title", "title"]),
            (["Company", "Industry"], ["A", "Electronics"], ["Q10", "Q20"], industry, ("Q20",), ["title", "title"]),
        ]
        for header, text, entities, original_types, claims, statuses in controls:
            with self.subTest(header=header, claims=claims, statuses=statuses, original_types=original_types):
                table = {"header": [header], "text": [header, text], "link": [["", ""], ["A", "Electronics"]]}
                types = {"Q11": original_types, "Q20": industry, "Q30": industry}
                inferred = industry_mentions(table, [entities], [statuses], direct_evidence={"title", "redirect"},
                                             industries=lambda _: claims, types=types.get, names=matches.get)
                self.assertEqual(list(inferred), [])
