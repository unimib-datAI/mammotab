import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia


class SourceEvidenceTests(unittest.TestCase):
    def run_snapshot(self, root, title, source, items, pages):
        snapshot, index, wikipedia = root / "items.bz2", root / "items.sqlite", root / "wiki.xml"
        write_snapshot(snapshot, items)
        write_wikipedia(wikipedia, [(100, title, source, None), *pages])
        indexed = cli("index", snapshot, index)
        self.assertEqual(indexed.returncode, 0, indexed.stderr)
        output = root / "dataset"
        generated = cli("run", "--complete-wiki", "--index", index, "--output", output, wikipedia)
        self.assertEqual(generated.returncode, 0, generated.stderr)
        return output, json.loads((output / "json/enwiki-100-1.json").read_text())

    def test_links_used_to_display_olympic_results_do_not_annotate_the_event(self):
        source = """{| class="wikitable"
! Year !! Age !! Slalom !! Event
|-
| [[1988 Winter Olympics|1988]] || 24 || [[Skiing at the 1988 Winter Olympics – Slalom|—]] || [[Skiing at the 1988 Winter Olympics – Slalom]]
|-
| [[1992 Winter Olympics|1992]] || 28 || [[Skiing at the 1992 Winter Olympics – Slalom|DNF1]] || [[Missing event]]
|-
| [[1994 Winter Olympics|1994]] || 30 || [[Skiing at the 1994 Winter Olympics – Slalom|Gold]] || [[Olympic gold medal|Gold]]
|}
"""
        titles = [f"{year} Winter Olympics" for year in (1988, 1992, 1994)] + [
            f"Skiing at the {year} Winter Olympics – Slalom" for year in (1988, 1992, 1994)
        ] + ["Olympic gold medal"]
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(titles, 1)]
        pages = [(i, label, "", None) for i, label in enumerate(titles, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            _, table = self.run_snapshot(Path(temporary), "Skier", source, items, pages)
            self.assertEqual(table["entity"][1:], [["Q1", "", "", "Q4"], ["Q2", "", "", "NIL"],
                                                     ["Q3", "", "", "Q7"]])
            self.assertEqual([row[2] for row in table["link_status"][1:]], ["unresolved"] * 3)
            self.assertEqual(table["link"][1][2], "Skiing_at_the_1988_Winter_Olympics_–_Slalom")

    def test_athletics_notes_distinguish_result_codes_from_named_events(self):
        rows = [
            ("DNF", "Men's Marathon", "—"), ("DNS", "Men's Marathon", "—"), ("DQ", "Men's Marathon", "—"),
            ("Men's Marathon", "Men's Marathon", "—"), ("N", "Men's Marathon", "—"),
            ("DNF", "DNF", "—"), ("DQ", "50 km Walk", "—"),
            ("DNF", "Women's Marathon", "—"), ("DNF", "Men's Marathon", "1st"),
        ]
        source = '{| class="wikitable"\n! Year !! Competition !! Venue !! Position !! Notes\n'
        athletics, sporting_event = statement("Q542"), statement("Q16510064")
        entries, pages = [item("Q16510064")], []
        for i, (note, event_name, position) in enumerate(rows):
            year, competition_id, event_id = 2007 + i, 10 + i, 20 + i
            competition = f"{year} World Championships in Athletics"
            event = f"{competition} – {event_name}"
            source += (f"|-\n| {year} || [[{competition}|{year} Championships]] || Venue {i} "
                       f"|| {position} || [[{event}|{note}]]\n")
            claims = {"P31": [sporting_event], "P641": [athletics]}
            if event_name != "Women's Marathon":
                claims["P361"] = [statement(f"Q{competition_id}")]
            aliases = {"en": ["DQ"]} if event_name == "50 km Walk" else None
            entries.append(item(f"Q{competition_id}", {"enwiki": competition}, {"P641": [athletics]}))
            entries.append(item(f"Q{event_id}", {"enwiki": event}, claims, aliases=aliases))
            pages.extend(((competition_id, competition, "", None), (event_id, event, "", None)))
        source += "|}\n"
        with tempfile.TemporaryDirectory() as temporary:
            output, table = self.run_snapshot(Path(temporary), "Runner", source, entries, pages)
            self.assertEqual([row[4] for row in table["entity"][1:]], ["", "", "", "Q23", "Q24", "Q25", "Q26", "Q27", "Q28"])
            self.assertEqual([row[4] for row in table["link_status"][1:]], ["unresolved"] * 3 + ["title"] * 6)
            self.assertEqual(table["text"][1][4], "DNF")
            self.assertEqual(table["link"][1][4], "2007_World_Championships_in_Athletics_–_Men's_Marathon")
            self.assertIn(["enwiki-100-1", "0", "4", "UNKNOWN"], read_csv(output / "gt/CEA_mammotab_gt.csv"))

    def test_link_to_an_incident_cannot_name_an_unknown_perpetrator(self):
        source = """{| class="wikitable"
! Incident !! Perpetrator !! Work
|-
| [[First]] || [[First|Unknown]] || [[Unknown (film)|Unknown]]
|-
| [[Second]] || [[Known person]] || [[Different work]]
|-
| [[Third]] || Unknown || [[Unknown (film)|Unknown]]
|}
"""
        titles = ["First", "Second", "Third", "Known person", "Unknown (film)", "Different work"]
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(titles, 1)]
        pages = [(i, label, "", None) for i, label in enumerate(titles, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            _, table = self.run_snapshot(Path(temporary), "Incident list", source, items, pages)
            self.assertEqual(table["entity"][1:], [["Q1", "", "Q5"], ["Q2", "Q4", "Q6"], ["Q3", "", "Q5"]])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["unresolved", "title", "unlinked"])

    def test_local_anchor_needs_unique_matching_section_evidence(self):
        source = """{| class="wikitable"
! Author !! Work
|-
| [[Alpha]] || [[#Part One|Novel A]]
|-
| [[Beta]] || [[#Cast|List of stories]]
|-
| [[Gamma]] || [[#Part One|Different title]]
|-
| [[Delta]] || [[#Ambiguous|Term]]
|}
"""
        authors = ("Alpha", "Beta", "Gamma", "Delta")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(authors, 1)] + [
            item("Q10", {"enwiki": "List of stories"}),
            item("Q11", {"enwiki": "Novel A"}),
            item("Q12", {"enwiki": "Term (book)"}, labels={"en": "Term"}),
            item("Q13", {"enwiki": "Term (film)"}, labels={"en": "Term"}),
        ]
        pages = [(i, label, "", None) for i, label in enumerate(authors, 1)] + [
            (11, "Novel A", "#REDIRECT [[List of stories#Part One]]", "List of stories"),
            (12, "Term (book)", "", "List of stories#Ambiguous"),
            (13, "Term (film)", "", "List of stories#Ambiguous"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            _, table = self.run_snapshot(Path(temporary), "List of stories", source, items, pages)
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q11", "", "", ""])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["section", "unresolved", "unresolved", "unresolved"])
            self.assertEqual(table["link"][1][1], "#Part_One")
            self.assertEqual(table["stats"]["nils"], 0)

    def test_film_languages_establish_cta_with_plain_text_language_cells(self):
        source = """{| class="wikitable"
! Film !! Language
|-
| [[First]] || English
|-
| [[Second]] || Italian
|-
| [[Third]] || Italian
|}
"""
        films = ("First", "Second", "Third")
        claims = ("Q10", "Q11", "Q11")
        items = [item(f"Q{i}", {"enwiki": label}, {"P31": [statement("Q11424")], "P364": [statement(claim)]})
                 for i, (label, claim) in enumerate(zip(films, claims), 1)] + [
            item("Q10", labels={"en": "English"}, claims={"P31": [statement("Q33742")]}),
            item("Q11", labels={"en": "Italian"}, claims={"P31": [statement("Q33742")]}),
            item("Q33742", claims={"P279": [statement("Q34770")]}),
            item("Q34770"),
        ]
        pages = [(i, label, "", None) for i, label in enumerate(films, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            output, table = self.run_snapshot(Path(temporary), "Film awards", source, items, pages)
            self.assertEqual([row[1] for row in table["entity"][1:]], ["", "", ""])
            self.assertEqual(table["col_type_basis"], {"1": "P364"})
            self.assertIn(["Q34770", 1.0], table["col_types"][1])
            self.assertIn(["enwiki-100-1", "1", "http://www.wikidata.org/entity/Q34770"],
                          read_csv(output / "gt/CTA_mammotab_gt.csv"))

    def test_existing_repaired_links_need_name_or_section_evidence(self):
        source = """{| class="wikitable"
! Place !! Mention
|-
| [[Alpha]] || [[Harbor<!-- note -->|Harbor\u200e]]
|-
| [[Beta]] || [[Festival<!-- note -->#Round|Ward East]]
|-
| [[Gamma]] || [[Festival&lrm;#Night|Night festival]]
|-
| [[Delta]] || [[Missing<!-- note -->|Missing]]
|}
"""
        places = ("Alpha", "Beta", "Gamma", "Delta")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(places, 1)] + [
            item("Q10", {"enwiki": "Harbor"}),
            item("Q11", {"enwiki": "Festival"}),
            item("Q12", {"enwiki": "Night festival"}),
        ]
        pages = [(i, label, "", None) for i, label in enumerate(places, 1)] + [
            (10, "Harbor", "", None),
            (11, "Festival", "", None),
            (12, "Night festival", "", "Festival#Night"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            output, table = self.run_snapshot(Path(temporary), "Places", source, items, pages)
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q10", "", "Q12", "NIL"])
            self.assertEqual([row[1] for row in table["link_status"][1:]],
                             ["repaired_title", "unresolved", "repaired_section", "nil"])
            self.assertEqual(table["stats"]["nils"], 1)
            self.assertIn(["enwiki-100-1", "1", "1", "UNKNOWN"],
                          read_csv(output / "gt/CEA_mammotab_gt.csv"))

    def test_direct_film_credits_support_composer_cta_without_adding_composer_cea(self):
        source = """{| class="wikitable"
! Film !! Score composer
|-
| [[First]] || Ada Gray
|-
| [[Second]] || Lee Stone
|-
| [[Third]] || Asha Mills
|}
"""
        films = ("First", "Second", "Third")
        composers = ("Ada Gray", "Lee Stone", "Asha Mills")
        items = [item(f"Q{i}", {"enwiki": label},
                      {"P31": [statement("Q11424")], "P86": [statement(f"Q{i + 10}")]})
                 for i, label in enumerate(films, 1)] + [
            item(f"Q{i}", labels={"en": label}, claims={"P31": [statement("Q5")], "P106": [statement("Q36834")]})
            for i, label in enumerate(composers, 11)
        ] + [item("Q36834", labels={"en": "composer"})]
        pages = [(i, label, "", None) for i, label in enumerate(films, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            output, table = self.run_snapshot(Path(temporary), "Film credits", source, items, pages)
            self.assertEqual([row[1] for row in table["entity"][1:]], ["", "", ""])
            self.assertEqual(table["col_type_basis"], {"1": "P86"})
            self.assertIn(["Q36834", 1.0], table["col_types"][1])
            self.assertIn(["enwiki-100-1", "1", "http://www.wikidata.org/entity/Q36834"],
                          read_csv(output / "gt/CTA_mammotab_gt.csv"))
            self.assertEqual(read_csv(output / "gt/CPA_mammotab_gt.csv"), [])

    def test_sibling_film_credits_support_cta_in_the_soundtrack_table(self):
        source = """{| class="wikitable"
! Film !! Year !! Score composer
|-
| [[First]] || 1970 || Ada Gray
|-
| [[Second]] || 1971 || Lee Stone
|-
| [[Third]] || 1972 || Asha Mills
|}

{| class="wikitable"
! Film !! Year !! Score composer !! Label
|-
| First (soundtrack) || 1970 || Ada Gray || [[Alpha Records]]
|-
| Second (soundtrack) || 1971 || Lee Stone || [[Beta Records]]
|-
| Third (soundtrack) || 1972 || Asha Mills || [[Gamma Records]]
|}
"""
        films = ("First", "Second", "Third")
        credits = ("Ada Gray", "Lee Stone", "Asha Mills")
        labels = ("Alpha Records", "Beta Records", "Gamma Records")
        items = [item(f"Q{i}", {"enwiki": label},
                      {"P31": [statement("Q11424")], "P86": [statement(f"Q{i + 10}")]})
                 for i, label in enumerate(films, 1)] + [
            item(f"Q{i}", labels={"en": label}, claims={"P31": [statement("Q5")], "P106": [statement("Q36834")]})
            for i, label in enumerate(credits, 11)
        ] + [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(labels, 21)] + [item("Q36834", labels={"en": "composer"})]
        pages = [(i, label, "", None) for i, label in enumerate((*films, *labels), 1)]
        with tempfile.TemporaryDirectory() as temporary:
            output, donor = self.run_snapshot(Path(temporary), "Film scores", source, items, pages)
            soundtrack = json.loads((output / "json/enwiki-100-2.json").read_text())
            self.assertEqual(donor["col_type_basis"], {"2": "P86"})
            self.assertEqual(soundtrack["col_type_basis"], {"2": "P86_sibling"})
            self.assertEqual([row[:3] for row in soundtrack["entity"][1:]], [["", "", ""]] * 3)
            self.assertIn(["enwiki-100-2", "2", "http://www.wikidata.org/entity/Q36834"],
                          read_csv(output / "gt/CTA_mammotab_gt.csv"))

    def test_plain_redirect_to_section_requires_the_mentioned_entity(self):
        source = """{| class="wikitable"
! Source !! Subject
|-
| [[Alpha]] || [[Regional Bulletin]]
|-
| [[Beta]] || [[Archive redirect|Environmental Department]]
|-
| [[Gamma]] || [[Old tournament name|Annual Local Cup]]
|-
| [[Delta]] || [[Whole-page alias|Generic Whole-page Alias]]
|}
"""
        rows = ("Alpha", "Beta", "Gamma", "Delta")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(rows, 1)] + [
            item("Q10", {"enwiki": "Environmental Department"}, labels={"en": "Environmental Department"}),
            item("Q11", {"enwiki": "Old tournament name"}, labels={"en": "Annual Local Cup"}),
            item("Q20", {"enwiki": "Cup Competitions"}),
        ]
        pages = [(i, label, "", None) for i, label in enumerate(rows, 1)] + [
            (10, "Environmental Department", "", None),
            (20, "Cup Competitions", "", None),
            (21, "Regional Bulletin", "", "Environmental Department#Official publications"),
            (22, "Archive redirect", "", "Environmental Department#Archives"),
            (23, "Old tournament name", "", "Cup Competitions#Recent tournaments"),
            (24, "Whole-page alias", "", "Environmental Department"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            _, table = self.run_snapshot(Path(temporary), "Selected topics", source, items, pages)
            self.assertEqual([row[1] for row in table["entity"][1:]], ["", "Q10", "Q11", "Q10"])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["unresolved", "redirect", "section", "redirect"])

    def test_heading_abbreviations_and_lifespan_links_keep_the_visible_name(self):
        source = """{| class="wikitable"
! {{Abbr|No.|Number}} !! Name<br>(birth–death) !! Party
|-
| 1 || '''{{sortname|Ada|Gray}}'''<br>(1899–1979)<br>''1st term'' || [[Blue Party]]<br>(1899–1979)
|-
| 2 || [[Lee Stone]]<br>({{Born in|1946}}) || [[Gold Party]]
|-
| 3 || [[Asha Mills]]<br>(1950–2020) || [[Green Party]]
|}
"""
        names = ("Ada Gray", "Lee Stone", "Asha Mills", "Blue Party", "Gold Party", "Green Party")
        items = [item(f"Q{i}", {"enwiki": label}, {"P31": [statement("Q5")]}) for i, label in enumerate(names, 1)]
        pages = [(i, label, "", None) for i, label in enumerate(names, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            _, table = self.run_snapshot(Path(temporary), "People in office", source, items, pages)
            self.assertEqual(table["header"][0][0], "No.")
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q1", "Q2", "Q3"])
            self.assertEqual(table["link"][1][2], "")
            self.assertEqual(" ".join(table["text"][1][1].split()), "Ada Gray (1899-1979) 1st term")

    def test_literal_template_repairs_keep_redlinks_and_distinguish_address_ranges(self):
        source = """{| class="wikitable"
! Source !! Listing name !! Crater
|-
| [[Alpha]] || [[Violet{{ndash}}Lane|VioletLane]] || [[Huang Ts{{wg-apos}}ai (crater)|Huang Tsai]]
|-
| [[Beta]] || [[Hill Road 20{{ndash}}22|Hill Road 20–22]] || [[Bel{{softsign}}kovich (crater)|Belkovich]]
|-
| [[Gamma]] || [[Unknown{{ndash}}Place|UnknownPlace]] || [[Ma{{ayin}}at|Maat]]
|}
"""
        rows = ("Alpha", "Beta", "Gamma")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(rows, 1)] + [
            item("Q10", {"enwiki": "Violet–Lane"}),
            item("Q11", {"enwiki": "Hill Road 20–22"}, labels={"en": "Hill Road 22"}),
            item("Q12", {"enwiki": "Belʹkovich (crater)"}, {"P31": [statement("Q1348589")]}),
            item("Q13", {"enwiki": "Ma'at"}),
        ]
        pages = [(i, label, "", None) for i, label in enumerate(rows, 1)] + [
            (10, "Violet–Lane", "", None),
            (11, "Hill Road 20–22", "", None),
            (12, "Belʹkovich (crater)", "", None),
            (13, "Ma'at", "", None),
            (14, "Maʽat", "", "Ma'at"),
        ]
        with tempfile.TemporaryDirectory() as temporary:
            _, table = self.run_snapshot(Path(temporary), "Repaired links", source, items, pages)
            self.assertEqual([row[1:] for row in table["entity"][1:]], [["Q10", "NIL"], ["", "Q12"], ["NIL", ""]])
            self.assertEqual([row[1:] for row in table["link_status"][1:]],
                             [["repaired_title", "nil"], ["unresolved", "repaired_title"], ["nil", "unresolved"]])

    def test_magic_pipe_restores_the_display_and_checks_the_link_identity(self):
        source = """{| class="wikitable"
! Name !! Publisher !! Release date !! Platform
|-
| [[Battle Arena (video game){{!}}Battle Arena]] || [[Alpha Press]] || 1982 || Computer A
|-
| [[Frenzy{{!}}Frenzy]] || [[Beta Press]] || 1983 || Computer B
|-
| [[A missing video game{{!}}Lost Game]] || [[Gamma Press]] || 1984 || Computer C
|}
"""
        publishers = ("Alpha Press", "Beta Press", "Gamma Press")
        titles = (*publishers, "Battle Arena (video game)", "Frenzy")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(publishers, 1)] + [
            item("Q10", {"enwiki": titles[3]}, {"P31": [statement("Q7889")]}, labels={"en": "Battle Arena"}),
            item("Q11", {"enwiki": titles[4]}, {"P31": [statement("Q11424")]}, labels={"en": "Frenzy"}),
        ]
        pages = [(i, label, "", None) for i, label in enumerate(titles, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            output, table = self.run_snapshot(Path(temporary), "List of retro games", source, items, pages)
            self.assertEqual([row[0] for row in table["text"][1:]], ["Battle Arena", "Frenzy", "Lost Game"])
            self.assertEqual([row[0] for row in table["entity"][1:]], ["Q10", "", "NIL"])
            self.assertEqual([row[0] for row in table["link_status"][1:]], ["expanded_pipe", "unresolved", "nil"])
            self.assertEqual(table["link"][1][0], "Battle_Arena_(video_game){{!}}Battle_Arena")
            self.assertIn(["enwiki-100-1", "1", "0", "UNKNOWN"], read_csv(output / "gt/CEA_mammotab_gt.csv"))

    def test_okina_repairs_keep_real_red_links_and_require_a_matching_title(self):
        source = """{| class="wikitable"
! Place !! Mention
|-
| [[Alpha]] || [[Fa{{okina}}a{{okina}}ā|Faaā]]
|-
| [[Beta]] || [[Nuku{{fakau'a}}alofa|Another city]]
|-
| [[Gamma]] || [[Hi{{okina}}iaka Montes|Hiiaka Montes]]
|-
| [[Delta]] || [[Hale Pa{{okina}}i|Hale Pai]]
|}
"""
        places = ("Alpha", "Beta", "Gamma", "Faʻaʻā", "Nukuʻalofa", "Delta", "Lahainaluna High School")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(places, 1)]
        pages = [(i, label, "", None) for i, label in enumerate(places, 1)] + [(8, "Hale Paʻi", "", "Lahainaluna High School")]
        with tempfile.TemporaryDirectory() as temporary:
            _, table = self.run_snapshot(Path(temporary), "Places", source, items, pages)
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q4", "", "NIL", ""])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["repaired_title", "unresolved", "nil", "unresolved"])
            self.assertEqual(table["stats"]["nils"], 1)

    def test_verified_template_targets_are_blue_but_only_exact_roles_get_qids(self):
        source = """{| class="wikitable"
! Player !! Pos. !! Extra
|-
| [[Alpha]] || [[{{fb position|FW}}|FW]] || [[{{party color|Progressive Federal Party}}|Party]]
|-
| [[Beta]] || [[{{fb position|GK}}|GK]] || [[{{fb position|FW}}|FW]]
|-
| [[Gamma]] || [[{{fb position|ST}}|ST]] || [[{{unknown|FW}}|Undocumented]]
|}
"""
        titles = ("Alpha", "Beta", "Gamma", "Forward (association football)", "Goalkeeper (association football)")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(titles, 1)]
        pages = [(i, label, "", None) for i, label in enumerate(titles, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            output, table = self.run_snapshot(Path(temporary), "Players", source, items, pages)
            self.assertEqual([row[1:] for row in table["entity"][1:]], [["Q4", ""], ["Q5", ""], ["", "NIL"]])
            self.assertEqual([row[1:] for row in table["link_status"][1:]],
                             [["template_position", "unresolved"], ["template_position", "unresolved"], ["unresolved", "nil"]])
            self.assertEqual(table["stats"]["nils"], 1)
            annotations = read_csv(output / "gt/CEA_mammotab_gt.csv")
            self.assertIn(["enwiki-100-1", "0", "2", "UNKNOWN"], annotations)
            self.assertIn(["enwiki-100-1", "2", "2", "NIL"], annotations)

    def test_exact_film_repeat_is_exported_without_reweighting_direct_evidence(self):
        source = """{| class="wikitable"
! Class !! Film
|-
| [[Alpha]] || [[Aster (film)|Aster]]
|-
| [[Beta]] || [[Birch (film)|Birch]]
|-
| [[Gamma]] || [[Clover (2002 film)|Clover]]
|-
| [[Delta]] || Aster
|-
| [[Epsilon]] || Clover
|}
"""
        classes = ("Alpha", "Beta", "Gamma", "Delta", "Epsilon")
        titles = ("Aster (film)", "Birch (film)", "Clover (2002 film)", "Clover (2020 film)")
        items = [item(f"Q{i}", {"enwiki": label}) for i, label in enumerate(classes, 1)] + [
            item(f"Q{i}", {"enwiki": label},
                 {"P31": [statement("Q11424")], "P179": [statement("Q20")]}) for i, label in enumerate(titles, 6)
        ] + [
            item("Q20", claims={"P31": [statement("Q24856")]}),
            item("Q21", {"enwiki": "Aster (music video)"}, {"P31": [statement("Q193977")]}, labels={"en": "Aster"}),
            item("Q193977", claims={"P279": [statement("Q11424")]}),
        ]
        pages = [(i, label, "", None) for i, label in enumerate(classes + titles, 1)]
        with tempfile.TemporaryDirectory() as temporary:
            output, table = self.run_snapshot(Path(temporary), "Films", source, items, pages)
            self.assertEqual([row[1] for row in table["entity"][1:]], ["Q6", "Q7", "Q8", "Q6", ""])
            self.assertEqual([row[1] for row in table["link_status"][1:]], ["title", "title", "title", "row_p179", "unlinked"])
            self.assertEqual(table["stats"]["entities_found"], 8)
            self.assertEqual(table["stats"]["entities_inferred"], 1)
            self.assertIn(["enwiki-100-1", "3", "1", "http://www.wikidata.org/entity/Q6"],
                          read_csv(output / "gt/CEA_mammotab_gt.csv"))
