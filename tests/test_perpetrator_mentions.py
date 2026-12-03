import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.perpetrator_mentions import PERPETRATOR_STATUS, perpetrator_mention


class PerpetratorMentionTests(unittest.TestCase):
    def test_requires_a_unique_direct_human_with_the_visible_name(self):
        types = {"Q10": {"Q1174599"}, "Q11": {"Q13406463"}, "Q12": {"Q43229"},
                 "Q20": {"Q5"}, "Q21": {"Q5"}, "Q22": {"Q43229"}}
        names = {"Q20": ("Known Person", "Visible Person"), "Q21": ("Visible Person",), "Q22": ("Visible Person",)}
        for header, text, linked, actors, expected in (
            ("Perpetrator", "Visible Person", "Q10", ("Q20", "Q22"), "Q20"),
            ("Perpetrator", "Similar Person", "Q10", ("Q20",), ""),
            ("Perpetrator", "Visible Person", "Q10", ("Q20", "Q21"), ""),
            ("Perpetrator", "Visible Person", "Q10", ("Q22",), ""),
            ("Perpetrator", "Unknown Soldier", "Q11", ("Q20",), ""),
            ("Perpetrator", "A Named Organization", "Q12", (), None),
            ("Perpetrator", "A Named Person", "Q20", (), None),
            ("Incident", "Visible Person", "Q10", ("Q20",), None),
        ):
            with self.subTest(header=header, linked=linked, actors=actors):
                result = perpetrator_mention(header, text, linked, hierarchy=types.__getitem__, types=types.__getitem__,
                                             perpetrators=lambda _: actors, names=names.__getitem__)
                self.assertEqual(result, expected)

    def test_complete_pipeline_keeps_actor_controls_and_rejects_incident_location_cpa(self):
        venues = [f"Town {n}" for n in range(1, 7)]
        countries = ["Demo Country A", "Demo Country B"] * 3
        targets = ["Incident One", "Incident Two", "Incident List", "Direct Human", "Direct Organization", "Missing Person"]
        visible = ["Unindexed Name", "Visible Person", "Unknown Soldier", "Direct Human", "Direct Organization", "Missing Person"]
        text = ['{| class="wikitable"', "! Perpetrator !! Location !! Country"]
        for link, label, venue, country in zip(targets, visible, venues, countries):
            text.extend(("|-", f"| [[{link}|{label}]] || [[{venue}]] || [[{country}]]"))
        text.append("|}")
        items = [
            item("Q1", {"enwiki": targets[0]}, {"P31": [statement("Q1190554")], "P276": [statement("Q11")]}),
            item("Q2", {"enwiki": targets[1]}, {"P31": [statement("Q1174599")], "P276": [statement("Q12")],
                                                "P8031": [statement("Q8")]}),
            item("Q3", {"enwiki": targets[2]}, {"P31": [statement("Q13406463")], "P276": [statement("Q13")]},
                 aliases={"en": ["Unknown Soldier"]}),
            item("Q4", {"enwiki": targets[3]}, {"P31": [statement("Q5")]}),
            item("Q6", {"enwiki": targets[4]}, {"P31": [statement("Q43229")]}),
            item("Q8", claims={"P31": [statement("Q5")]}, labels={"en": "Canonical Name"}, aliases={"en": ["Visible Person"]}),
            item("Q20", {"enwiki": countries[0]}),
            item("Q21", {"enwiki": countries[1]}),
            *(item(f"Q{i}", {"enwiki": venue}, {"P17": [statement(f"Q{20 + (i - 11) % 2}")]})
              for i, venue in enumerate(venues, 11)),
        ]
        pages = [(i, name, "", None) for i, name in enumerate([*targets[:-1], *venues, *countries[:2]], 10)]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
            write_snapshot(snapshot, items)
            write_wikipedia(wikipedia, [(100, "List of incidents", "\n".join(text), None), *pages])
            output = root / "dataset"
            for result in (cli("index", snapshot, index),
                           cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)):
                self.assertEqual(result.returncode, 0, result.stderr)
            table = json.loads((output / "json/enwiki-100-1.json").read_text())
            positions = {row[0]: n for n, row in enumerate(table["text"][1:], 1)}
            expected = (("", "unresolved"), ("Q8", PERPETRATOR_STATUS), ("", "unresolved"),
                        ("Q4", "title"), ("Q6", "title"), ("NIL", "nil"))
            for label, (entity, method) in zip(visible, expected):
                coordinate = positions[label]
                self.assertEqual(table["entity"][coordinate][0], entity)
                self.assertEqual(table["link_status"][coordinate][0], method)
            self.assertEqual(table["stats"]["perpetrator_inferences"], 1)
            self.assertEqual(read_csv(output / "gt/CPA_mammotab_gt.csv"), [["enwiki-100-1", "1", "2", "P17"]])
