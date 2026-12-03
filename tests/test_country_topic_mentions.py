import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.country_topic_mentions import COUNTRY_TOPIC_STATUS, country_topic_item


class CountryTopicMentionTests(unittest.TestCase):
    def test_requires_exact_role_article_and_three_way_country_agreement(self):
        names = {
            "Exampleland": "Q1", "EL": "Q1", "Otherland": "Q2", "Example Province": "Q9",
            "the Example Stateland": "Q3", "Example Stateland": "Q1",
        }
        source = "Wind power in Exampleland"

        def find(link, visible="Exampleland", header="Country", *, claims=("Q1",), terminal=source, exists=True,
                 is_country=True):
            return country_topic_item(
                header, visible, link, "Q100", resolve_topic=lambda _: (terminal, exists),
                canonical_country=lambda name: names.get(name, ""), countries=lambda _: claims,
                is_country=lambda _: is_country,
            )

        link = ":Wind_power_in_Exampleland"
        self.assertEqual(find(link), "Q1")
        self.assertEqual(find(link, "EL", terminal="Renewable energy in Exampleland"), "Q1")
        self.assertEqual(find(link, header="Topic"), "")
        self.assertEqual(find(link, visible=source), "")
        self.assertEqual(find(link, visible="Example Province"), "")
        self.assertEqual(find(link, "Otherland"), "")
        self.assertEqual(find(link, claims=("Q1", "Q2")), "")
        self.assertEqual(find(link, is_country=False), "")
        self.assertEqual(find(link + "%23History"), "")
        self.assertEqual(find(link, terminal="Electricity sector in Otherland"), "")
        self.assertEqual(find(link, terminal="Education in Exampleland"), "")
        self.assertEqual(find(link, exists=False), "")
        self.assertEqual(find(":Wind_power_in_the_Example_Stateland", terminal="Wind power in the Example Stateland"), "")

    def test_country_and_topic_cells_keep_the_same_raw_links_in_all_exports(self):
        raw = """{| class="wikitable"
! Site !! Country !! Energy topic
|-
| [[Site A]] || [[:Wind power in Exampleland|Exampleland]] || [[:Wind power in Exampleland|Exampleland]]
|-
| [[Site B]] || [[:Wind power in the Secondland|SL]] || [[Energy in Secondland]]
|-
| [[Site C]] || [[:Electricity sector in Thirdland|Thirdland]] || [[Electricity sector in Thirdland]]
|}
"""
        names = ("Exampleland", "Secondland", "Thirdland")
        topics = ("Wind power in Exampleland", "Energy in Secondland", "Electricity sector in Thirdland")
        entries = [
            item(f"Q{i}", {"enwiki": f"Site {letter}"}, {"P31": [statement("Q101")], "P17": [statement(f"Q{10+i}")]})
            for i, letter in enumerate("ABC", 1)
        ] + [
            item(f"Q{10+i}", {"enwiki": name}, {"P31": [statement("Q3624078")]})
            for i, name in enumerate(names, 1)
        ] + [
            item(f"Q{20+i}", {"enwiki": topic}, {"P31": [statement("Q102")], "P17": [statement(f"Q{10+i}")]})
            for i, topic in enumerate(topics, 1)
        ] + [item("Q101"), item("Q102"), item("Q3624078", claims={"P279": [statement("Q6256")]})]
        pages = [(100, "Energy sites", raw, None)] + [
            (i, label, "", None)
            for i, label in enumerate((*[f"Site {letter}" for letter in "ABC"], *names, *topics), 1)
        ] + [
            (50, "SL", "", "Secondland"),
            (51, "Wind power in the Secondland", "", "Energy in Secondland"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wiki = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, entries)
            write_wikipedia(wiki, pages)
            indexed = cli("index", snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            output = root / "dataset"
            exported = cli("run", "--complete-wiki", "--index", index, "--output", output, wiki)
            self.assertEqual(exported.returncode, 0, exported.stderr)
            table_id = "enwiki-100-1"
            data = json.loads((output / "json" / f"{table_id}.json").read_text())
            self.assertEqual([row[1:] for row in data["entity"][1:]],
                             [["Q11", "Q21"], ["Q12", "Q22"], ["Q13", "Q23"]])
            self.assertEqual([row[1:] for row in data["link_status"][1:]], [[COUNTRY_TOPIC_STATUS, "title"]] * 3)
            self.assertEqual([row[1] for row in data["link"][1:]], [":Wind_power_in_Exampleland",
                             ":Wind_power_in_the_Secondland", ":Electricity_sector_in_Thirdland"])
            self.assertEqual([row[1] for row in data["text"][1:]], ["Exampleland", "SL", "Thirdland"])
            self.assertEqual(data["col_type_perfect"][1:], ["Q3624078", "Q102"])
            self.assertIn([table_id, "0", "1", "http://www.wikidata.org/entity/Q11"],
                          read_csv(output / "gt" / "CEA_mammotab_gt.csv"))
            self.assertIn([table_id, "1", "http://www.wikidata.org/entity/Q3624078"],
                          read_csv(output / "gt" / "CTA_mammotab_gt.csv"))
            self.assertIn([table_id, "0", "1", "P17"], read_csv(output / "gt" / "CPA_mammotab_gt.csv"))
            self.assertEqual(data["stats"]["nils"], 0)


if __name__ == "__main__":
    unittest.main()
