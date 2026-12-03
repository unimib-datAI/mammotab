import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.linked_cell_values import is_linked_competition_phase


class CompetitionPhaseEvidenceTests(unittest.TestCase):
    def setUp(self):
        self.types = {
            "Q10": ("Q27020041",), "Q11": ("Q28089258",), "Q12": ("Q28089258",),
            "Q13": ("Q107540719",), "Q14": ("Q18536594",), "Q15": ("Q26132862",),
            "Q16": ("Q27020041",), "Q17": ("Q2089242",), "Q18": ("Q53945096",),
        }
        self.sports = {f"Q{number}": ("Q2736",) for number in (10, 12, 13, 14, 15, 16, 17, 18, 19, 20)}
        self.names = {
            "Q10": ("2025–26 AFC Champions League Two",),
            "Q11": ("2025–26 AFC Champions League Two knockout stage",),
            "Q12": ("2018 AFC Cup knockout stage",),
            "Q13": ("UEFA Euro 1976",),
            "Q14": ("Football at the 1996 Summer Olympics – men's tournament",),
            "Q15": ("Football at the 1992 Summer Olympics",),
            "Q16": ("2000–01 Asian Cup Winners' Cup",),
            "Q17": ("2026–27 AFC Champions League Elite league stage",),
            "Q18": ("2026 World Baseball Classic Pool A",),
            "Q19": ("2018 AFC Cup finals",),
        }
        self.claims = {
            ("Q11", 361): ("Q10",), ("Q13", 3450): ("Q260858",), ("Q16", 3450): ("Q312249",),
        }

    def matches(self, item, text, anchor, title=None, *, use_claims=True, resolved_title=None):
        return is_linked_competition_phase(
            text, title or self.names[item][0], anchor, item, source_match=lambda: (("Q20",), "title"),
            types=lambda qid: self.types.get(qid, ()), sports=lambda qid: self.sports.get(qid, ()),
            names=lambda qid: self.names.get(qid, ()),
            claims=(lambda qid, predicate: self.claims.get((qid, predicate), ())) if use_claims else None,
            resolve=lambda title: (resolved_title or title, True), label=lambda qid: self.names.get(qid, ("",))[0],
        )

    def test_exact_displayed_phase_and_attested_spelling_variants(self):
        for value, anchor in (
            ("Final", "Final"), ("Group stage", "Group stage"), ("Second round", "Second round"),
            ("Preliminary round", "Preliminary round"),
            ("Inter-zone play-off semi-final", "Inter-zone play-off semi-finals"),
        ):
            with self.subTest(value=value):
                self.assertTrue(self.matches("Q10", value, anchor))
        self.assertTrue(self.matches("Q16", "Second round", "Round of 16"))
        self.assertFalse(self.matches("Q10", "Second round", "Round of 16"))
        self.assertFalse(self.matches("Q10", "Final", "Final", use_claims=False))
        self.assertFalse(self.matches("Q10", "Final", "Awards"))

    def test_additional_round_names_require_the_same_display_and_anchor(self):
        for value in ("First round", "Third round", "Fourth round", "Fifth round", "Round of 32"):
            with self.subTest(value=value):
                self.assertTrue(self.matches("Q10", value, value))
                self.assertFalse(self.matches("Q10", value, "Knockout stage"))
        self.assertFalse(self.matches("Q10", "Round of 32", "Second round"))

    def test_olympic_medal_aliases_require_the_exact_canonical_knockout_host(self):
        title = "Football at the 2012 Summer Olympics – Men's tournament – Knockout stage"
        self.names["Q12"] = (title,)
        self.assertTrue(self.matches("Q12", "Final", "Gold medal match"))
        self.assertTrue(self.matches("Q12", "Third place match", "Bronze medal match"))
        self.assertFalse(self.matches("Q12", "Final", "Bronze medal match"))
        self.assertFalse(self.matches("Q12", "Third place match", "Third place match"))
        self.assertFalse(self.matches("Q12", "Final", ""))
        self.assertFalse(self.matches("Q12", "Final", "Gold medal match", resolved_title="Olympic football final"))
        self.assertFalse(self.matches("Q10", "Final", "Gold medal match"))

    def test_fifa_ordinal_group_stages_require_exact_edition_and_series(self):
        self.names["Q10"] = ("1974 FIFA World Cup",)
        self.claims["Q10", 3450] = ("Q19317",)
        self.assertTrue(self.matches("Q10", "First group stage", "First group stage"))
        self.assertTrue(self.matches("Q10", "Second group stage", "Second group stage"))
        self.assertFalse(self.matches("Q10", "Second group stage", "First group stage"))
        self.assertFalse(self.matches("Q10", "First group stage", "First group stage", "1974 FIFA World Cup Group A"))
        self.claims["Q10", 3450] = ()
        self.assertFalse(self.matches("Q10", "First group stage", "First group stage"))

    def test_knockout_sport_requires_the_exact_unique_named_tournament_parent(self):
        self.assertTrue(self.matches("Q11", "Round of 16", "Round of 16"))
        self.assertFalse(self.matches("Q11", "Round of 16", "Round of 16", "Different knockout stage"))
        self.claims["Q11", 361] = ("Q10", "Q16")
        self.assertFalse(self.matches("Q11", "Round of 16", "Round of 16"))
        self.claims["Q11", 361] = ("Q10",)
        self.sports["Q11"] = ("Q5372",)
        self.assertFalse(self.matches("Q11", "Round of 16", "Round of 16"))

    def test_competition_edition_and_exact_olympic_football_titles(self):
        self.assertTrue(self.matches("Q13", "Group stage", "Group stage"))
        self.claims["Q13", 3450] = ()
        self.assertFalse(self.matches("Q13", "Group stage", "Group stage"))
        self.assertTrue(self.matches("Q14", "Group C", "Group C"))
        self.assertTrue(self.matches("Q15", "Group D", "Group D"))
        self.assertFalse(self.matches("Q14", "Group C", "Group C", "1996 Olympic Group C tennis event"))
        self.assertFalse(self.matches("Q14", "Group C", "Group C", use_claims=False))

    def test_named_finals_and_standalone_league_or_pool_remain_specific(self):
        self.types["Q19"] = ("Q27020041",)
        self.assertFalse(self.matches("Q19", "Final", ""))
        self.assertFalse(self.matches("Q19", "Final", "Final"))
        self.assertFalse(self.matches("Q17", "League stage", "East region"))
        self.assertFalse(self.matches("Q18", "Pool A", "Pool A"))
        self.assertFalse(self.matches("Q18", "Group A", "Group A"))

    def test_exact_aff_edition_does_not_inherit_the_names_of_its_sections(self):
        self.names["Q10"] = ("2008 AFF Suzuki Cup", "2008 AFF Suzuki Cup Final", "2008 AFF Suzuki Cup Semi-finals")
        self.claims["Q10", 3450] = ("Q862567",)
        title = "2008 AFF Championship"
        self.assertTrue(self.matches("Q10", "Semi-finals", "Semifinals", title))
        self.assertTrue(self.matches("Q10", "Final", "Final", title))
        self.assertFalse(self.matches("Q10", "Final", "Final", title, resolved_title="2009 AFF Championship"))
        self.assertFalse(self.matches("Q10", "Final", "Final", "2008 AFF Suzuki Cup Final"))
        self.claims["Q10", 3450] = ()
        self.assertFalse(self.matches("Q10", "Semi-finals", "Semifinals", title))


class CompetitionPhaseTests(unittest.TestCase):
    def test_exact_phase_keeps_its_link_without_inheriting_the_whole_competition(self):
        rows = (
            ("Alpha", "Example season#Quarterfinals", "Quarter-finals"),
            ("Beta", "Example knockout stage#Round of 16", "Round of 16"),
            ("Gamma", "Example season#Group B", "Group B"),
            ("Delta", "Example competition Group C#Group C", "Group C"),
            ("Epsilon", "Example season#Group D", "Group D"),
            ("Zeta", "Other sport season#Group E", "Group E"),
            ("Eta", "Example season#First match", "Third place game"),
            ("Theta", "Example season#Top 16", "Top 16"),
            ("Iota", "Example season#Top 32", "Top 32"),
        )
        raw = '{| class="wikitable"\n! Club !! Stage !! Competition\n'
        for (club, target, visible), group in zip(rows, "HIJKLMNOP", strict=True):
            raw += (f"|-\n| [[{club}]] || [[{target}|{visible}]] || "
                    f"[[Example season#Group {group}|Group {group}]]\n")
        raw += "|}\n"
        raw += "\n" + raw.replace("!! Stage !!", "!! Round !!")
        basketball = {"P641": [statement("Q5372")]}
        season = {"P31": [statement("Q27020041")]}
        named = (
            (200, "Club records", "Q200", {**basketball, "P31": [statement("Q13406463")]}),
            (201, "Example season", "Q201", {**basketball, **season}),
            (202, "Example knockout stage", "Q202", {**basketball, "P31": [statement("Q28089258")]}),
            (203, "Example competition Group C", "Q203", {**basketball, **season}),
            (204, "Other sport season", "Q204", {**season, "P641": [statement("Q2736")]}),
            (205, "Competition Group D", "Q205", {**basketball, "P31": [statement("Q53945096")]}),
        )
        entries = [item(qid, {"enwiki": name}, claims, labels={"en": "Group D" if page == 205 else name})
                   for page, name, qid, claims in named]
        entries.extend(item(f"Q{page}", {"enwiki": club}) for page, (club, _, _) in enumerate(rows, 1))
        pages = [(page, club, "", None) for page, (club, _, _) in enumerate(rows, 1)]
        pages.extend((page, name, raw if page == 200 else "", None) for page, name, _, _ in named[:-1])
        pages.append((205, "Competition Group D", "#REDIRECT [[Example season#Group D]]", "Example season#Group D"))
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
            ground_truth = read_csv(output / "gt/CEA_mammotab_gt.csv")
            for ordinal, heading in enumerate(("Stage", "Round"), 1):
                with self.subTest(heading=heading):
                    name = f"enwiki-200-{ordinal}"
                    table = json.loads((output / "json" / f"{name}.json").read_text())
                    offset = len(table["header"])
                    self.assertEqual(table["header"][-1][1], heading)
                    self.assertEqual([row[1] for row in table["text"][offset:]], [row[2] for row in rows])
                    self.assertEqual([row[1] for row in table["link"][offset:]],
                                     [row[1].replace(" ", "_") for row in rows])
                    self.assertEqual([row[1] for row in table["entity"][offset:]],
                                     ["", "", "", "Q203", "Q205", "Q204", "Q201", "", ""])
                    self.assertEqual([row[1] for row in table["link_status"][offset:]], [
                        "unresolved", "unresolved", "unresolved", "title", "section", "title", "title", "unresolved",
                        "unresolved",
                    ])
                    self.assertTrue(all(row[2] == "Q201" for row in table["entity"][offset:]))
                    for row in (0, 1, 2, 7, 8):
                        self.assertIn([name, str(row), "1", "UNKNOWN"], ground_truth)
                    self.assertEqual(table["stats"]["nils"], 0)
