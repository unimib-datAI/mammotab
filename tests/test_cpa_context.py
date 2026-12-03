import csv
from collections import Counter
import gzip
import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, script, statement, write_snapshot
from test_offline_pipeline import write_wikipedia
from utilities.wikidata_annotations import PredicateAnnotator


class ContextualCPATests(unittest.TestCase):
    def test_match_venue_does_not_infer_opponent_tenancy_or_ownership(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q1278116", "Q192597"), ("Q216037", "Q19593")}:
                    return ("P466",)
                if (target, subject) in {("Q1278116", "Q192597"), ("Q216037", "Q19593")}:
                    return ("P115",)
                if (subject, target) in {("Q619863", "Q19573"), ("Q1546623", "Q19571")}:
                    return ("P127",)
                if (target, subject) in {("Q619863", "Q19573"), ("Q1546623", "Q19571")}:
                    return ("P1830",)
                return ()

        annotator = PredicateAnnotator(Index())
        match_rows = [("", "Q1278116", "Q192597", "", ""), ("", "Q216037", "Q19593", "", "")]
        dates = [["Date", "Venue", "Opponents", "Result F-A", "Attendance"]]
        self.assertEqual(annotator.annotate(match_rows, wiki="enwiki", header=dates), {})

        facts = {(1, 2): "P466", (2, 1): "P115"}
        controls = [
            [["Date", "Venue", "Team", "Result F-A", "Attendance"]],
            [["Date of opening", "Venue", "Opponents", "Score", "Attendance"]],
            [["Date", "Venue", "Opponents", "", "Notes"]],
            [["", "Home venue ownership", "", "", ""], *dates],
        ]
        for header in controls:
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(match_rows, wiki="enwiki", header=header), facts)

        appearance_rows = [("", "", "", "Q19573", "Q619863"), ("", "", "", "Q19571", "Q1546623")]
        appearances = [["Position", "Player", "Date", "Opponent", "Ground"]]
        self.assertEqual(annotator.annotate(appearance_rows, wiki="enwiki", header=appearances), {})

        club_grounds = [["Position", "Player", "Date", "Owner", "Ground"]]
        self.assertEqual(annotator.annotate(appearance_rows, wiki="enwiki", header=club_grounds),
                         {(3, 4): "P1830", (4, 3): "P127"})

    def test_repeated_timeline_heading_keeps_only_distinct_country_support(self):
        class Index:
            def predicates(self, subject, target):
                return ("P17",) if (subject, target) in {("Q1016", "Q1016"), ("Q241", "Q241"), ("Q60", "Q30")} else ()

        annotator = PredicateAnnotator(Index())
        self_claims = [("Q1016", "Q1016"), ("Q241", "Q241"), ("Q131404661", "Q131404661")]
        title = "Timeline: State Sponsors of Terrorism"
        timeline = [[title, title]]
        self.assertEqual(annotator.annotate(self_claims, wiki="enwiki", header=timeline), {})
        self.assertEqual(annotator.annotate([*self_claims, ("Q60", "Q30")], wiki="enwiki", header=timeline),
                         {(0, 1): "P17"})
        for header in ([[title, "Country"]], [*timeline, ["City", "Country"]]):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(self_claims, wiki="enwiki", header=header),
                                 {(0, 1): "P17", (1, 0): "P17"})

    def test_unanimous_olympic_gold_medalist_tie_selects_winner(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q47409347", "Q2297435"), ("Q47450839", "Q119667")}:
                    return ("P710", "P1346")
                return ()

        rows = [("Q47409347", "Q2297435"), ("Q47450839", "Q119667")]
        annotator = PredicateAnnotator(Index())
        title = "Chronological summary of the 2018 Winter Olympics"
        for header in ([["Event", "Gold medalists"]], [["Event", "Gold medalist(s)"], ["Event", "Competitor(s)"]]):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header, source_title=title),
                                 {(0, 1): "P1346"})

        controls = [
            ([["Event", "Silver medalist(s)"]], title, rows),
            ([["Event", "Bronze medalist(s)"]], title, rows),
            ([["Event", "Competitor(s)"]], title, rows),
            ([["Event", "Gold medalist(s)"]], "Alpine skiing at the 2018 Winter Olympics", rows),
            ([["Event", "Gold medalist(s)"]], title, [*rows, ("Q1", "Q2")]),
            ([["Event", "Gold medalist(s)"]], title, rows[:1]),
        ]
        for header, source, evidence in controls:
            with self.subTest(header=header, source=source, evidence=evidence):
                self.assertEqual(annotator.annotate(evidence, wiki="enwiki", header=header, source_title=source), {})

        tied = Counter({"P710": 2, "P1346": 2, "P1923": 2})
        self.assertIsNone(annotator._majority(tied, 2, gold_medalist=True))

    def test_round_does_not_infer_a_season_of_the_competition(self):
        class Index:
            def predicates(self, subject, target):
                if subject in {"Q25315549", "Q45041157"} and target == "Q291808":
                    return ("P3450",)
                return ()

        rows = [("Q25315549", "Q291808", "Q25315549", ""),
                ("Q45041157", "Q291808", "Q45041157", "")]
        annotator = PredicateAnnotator(Index())
        for phase in ("Round", "Stage", "Progress"):
            with self.subTest(phase=phase):
                header = [["Season", "Competition", phase, "Club"]]
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {(0, 1): "P3450"})
        ambiguous = [["Year", "Competition", "Round", "Club"]]
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=ambiguous),
                         {(0, 1): "P3450", (2, 1): "P3450"})

    def test_round_does_not_infer_the_tournament_final_match(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q132529", "Q3745599"), ("Q101730", "Q585295")}:
                    return ("P3967",)
                return ()

        rows = [("Q132529", "", "Q3745599", "", "", "", "", "", "Q132529"),
                ("Q101730", "", "Q585295", "", "", "", "", "", "Q101730")]
        annotator = PredicateAnnotator(Index())
        for match in ("M", "Match"):
            with self.subTest(match=match):
                header = [["Tournament", "#", match, "Player", "Time", "At score", "Final     score", "Referee", "Round"]]
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {(0, 2): "P3967"})

        control = [["Tournament", "#", "Final match", "Player", "Time", "At score", "Final score", "Referee", "Round"]]
        tournaments = [(*row[:-1], "") for row in rows]
        self.assertEqual(annotator.annotate(tournaments, wiki="enwiki", header=control), {(0, 2): "P3967"})

    def test_round_does_not_infer_final_score_as_a_part_of_the_round(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q166121", "Q265007"), ("Q46943", "Q16957331"),
                                         ("Q1328726", "Q5371505"), ("Q1363969", "Q2369336")}:
                    return ("P527",)
                return ()

        rows = [("", "", "", "", "", "", "Q265007", "", "Q166121"),
                ("", "", "", "", "", "", "Q16957331", "", "Q46943")]
        annotator = PredicateAnnotator(Index())
        header = [["Tournament", "#", "M", "Player", "Time", "At score", "Final     score", "Referee", "Round"]]
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {})

        baseball = [("Q1328726", "Q5371505"), ("Q1363969", "Q2369336")]
        self.assertEqual(annotator.annotate(baseball, wiki="enwiki", header=[["Year", "Round"]]), {(0, 1): "P527"})

    def test_podcast_host_does_not_infer_cast_in_source_show(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q1", "Q10"), ("Q2", "Q20")}:
                    return ("P161",)
                return ()

        rows = [("", "Q1", "Q10", ""), ("", "Q2", "Q20", "")]
        annotator = PredicateAnnotator(Index())
        podcast = [["Podcast", "Television show(s) or film series", "Host(s)", "Start date"]]
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=podcast), {})
        for header in (
            [["Podcast", "Television show(s) or film series", "Original actor", "Start date"]],
            [["Format", "Television show(s) or film series", "Host(s)", "First airing"]],
        ):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {(1, 2): "P161"})

    def test_ceremony_date_does_not_infer_series_membership(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q1", "Q10"), ("Q2", "Q20")}:
                    return ("P179",)
                return ()

        rows = [("Q10", "Q1", ""), ("Q20", "Q2", "")]
        annotator = PredicateAnnotator(Index())
        for date_role in ("Date of ceremony", "Ceremony date"):
            header = [["Award", date_role, "Category"]]
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {})

        for header in ([["Award", "Ceremony", "Category"]], [["Series", "Edition", "Year"]]):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {(1, 0): "P179"})

    def test_candidate_party_keeps_its_stated_election_role(self):
        class Index:
            def predicates(self, subject, target):
                if subject in {"Q1", "Q2", "Q3", "Q4"} and target in {"Q10", "Q11", "Q12", "Q13"}:
                    return ("P102",)
                return ()

        rows = [("Q1", "", "Q10", "", "Q2", "", "Q11"), ("Q3", "", "Q12", "", "Q4", "", "Q13")]
        annotator = PredicateAnnotator(Index())
        expected = {(0, 2): "P102", (4, 6): "P102"}
        for incumbent in ("Incumbent", "Previous incumbent"):
            header = [[incumbent, "Party", "Party", "Cause", "Winner", "Party", "Party"]]
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), expected)

        unrelated = [["Incumbent", "Party", "Party", "Cause", "Candidate", "Party", "Party"]]
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=unrelated),
                         {**expected, (0, 6): "P102", (4, 2): "P102"})

    def test_won_and_runner_up_periods_do_not_infer_chronology(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q1", "Q10"), ("Q2", "Q20")}:
                    return ("P155",)
                return ()

        rows = [("Q1", "Q10"), ("Q2", "Q20")]
        annotator = PredicateAnnotator(Index())
        for header in ([["Years runners-up", "Years won"]], [["Winning seasons", "Runners-up seasons"]]):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {})

        succession = [["Season", "Previous season"]]
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=succession), {(0, 1): "P155"})

    def test_candidate_affiliation_does_not_infer_prior_seat_party(self):
        class Index:
            def predicates(self, subject, target):
                if subject in {"Q1", "Q2"} and target in {"Q10", "Q20", "Q30", "Q40"}:
                    return ("P102",)
                return ()

        rows = [("Q10", "Q30", "Q1"), ("Q20", "Q40", "Q2")]
        annotator = PredicateAnnotator(Index())
        aligned = [["2019    seat", "2024 seat", "2024 seat"], ["2019 seat", "Affiliate", "Candidate"], ["", "", ""]]
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=aligned), {(2, 1): "P102"})

        for header in (
            [["2019 seat", "2019 seat", "2024 seat"], ["2019 seat", "2019 seat", "Affiliate"]],
            [["2024 seat", "2024 seat", "2024 seat"], ["2024 seat", "Affiliate", "Candidate"]],
        ):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header),
                                 {(2, 0): "P102", (2, 1): "P102"})

    def test_stadium_city_does_not_infer_ownership_from_location(self):
        class Index:
            def predicates(self, subject, target):
                return {
                    ("Q1", "Q10"): ("P127", "P131"),
                    ("Q2", "Q20"): ("P127",),
                    ("Q3", "Q30"): ("P127",),
                }.get((subject, target), ())

        rows = [("Q10", "Q1"), ("Q20", "Q2"), ("Q30", "Q3")]
        annotator = PredicateAnnotator(Index())
        location = [["City", "Stadium"]]
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=location), {})
        self.assertEqual(annotator.annotate(rows, wiki="itwiki", header=location), {(1, 0): "P127"})
        controls = [
            [["Owner", "Stadium"]],
            [["Ownership", "Venue"], ["City", "Stadium"]],
            [["Municipality", "Municipally owned venue"], ["City", "Stadium"]],
            [["City", "Club"]],
        ]
        for header in controls:
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {(1, 0): "P127"})

    def test_stadium_city_retains_a_location_majority(self):
        class Index:
            def predicates(self, subject, target):
                return {
                    ("Q1", "Q10"): ("P127", "P131"),
                    ("Q2", "Q20"): ("P131",),
                    ("Q3", "Q30"): ("P127",),
                    ("Q4", "Q40"): ("P131",),
                    ("Q5", "Q50"): ("P131",),
                }.get((subject, target), ())

        rows = [("Q10", "Q1"), ("Q20", "Q2"), ("Q30", "Q3"), ("Q40", "Q4"), ("Q50", "Q5")]
        annotator = PredicateAnnotator(Index())
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=[["City", "Stadium"]]), {(1, 0): "P131"})

    def test_team_roster_venue_locations_do_not_infer_ownership_in_either_direction(self):
        class Index:
            def predicates(self, subject, target):
                ownership = {
                    ("Q13437", "Q1671970"),  # Benevento and Stadio Ciro Vigorito
                    ("Q19272", "Q3967888"),  # Cava de' Tirreni and Stadio Simonetta Lamberti
                }
                if (subject, target) in ownership:
                    return ("P1830",)
                if (target, subject) in ownership:
                    return ("P127",)
                return ()

        rows = [("", "Q13437", "Q1671970", "", ""), ("", "Q19272", "Q3967888", "", "")]
        annotator = PredicateAnnotator(Index())
        roster_headings = [
            ["Club", "City", "Stadium", "Capacity", "2009-10 season"],
            ["Team", "Town", "Venue", "Capacity", "Division"],
            ["Team", "Home City", "Arena", "Capacity", "Division"],
            ["Club", "Home City", "Stadium Name", "Capacity", "Season"],
        ]
        for header in roster_headings:
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=[header]), {})

        expected = {(1, 2): "P1830", (2, 1): "P127"}
        controls = [
            [["Club", "Owner", "Ground", "Capacity", "Season"]],
            [["Club", "City", "Ground", "Capacity", "Season"]],
            [["Division", "City", "Arena", "Capacity", "Season"]],
            [["Club", "City", "Stadium", "Transfer date", "Consideration"]],
            [["", "Municipal ownership", "Municipal ownership", "", ""], roster_headings[0]],
        ]
        for header in controls:
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), expected)
        self.assertEqual(annotator.annotate(rows, wiki="itwiki", header=[roster_headings[0]]), expected)

    def test_visit_veto_preserves_country_and_never_promotes_runner_up(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q10", "Q1"), ("Q20", "Q2"), ("Q30", "Q3")}:
                    return ("P17",)
                return {
                    ("Q1", "Q10"): ("P36", "P150"),
                    ("Q2", "Q20"): ("P36", "P150"),
                    ("Q3", "Q30"): ("P36",),
                }.get((subject, target), ())

        rows = [("Q1", "Q10"), ("Q2", "Q20"), ("Q3", "Q30")]
        annotator = PredicateAnnotator(Index())
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=[["Country", "Areas visited"]]),
                         {(1, 0): "P17"})
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=[["Country", "Capital visited"]]),
                         {(0, 1): "P36", (1, 0): "P17"})

    def test_sports_nationalities_do_not_turn_into_diplomatic_relations(self):
        class Index:
            def predicates(self, subject, target):
                if (subject, target) in {("Q10", "Q20"), ("Q11", "Q21"), ("Q20", "Q10"), ("Q21", "Q11")}:
                    return ("P530",)
                if (subject, target) in {("Q1", "Q10"), ("Q2", "Q11"), ("Q3", "Q20"), ("Q4", "Q21")}:
                    return ("P27",)
                return ()

        rows = [("Q10", "Q1", "Q20", "Q3"), ("Q11", "Q2", "Q21", "Q4")]
        sports = [["Country", "Player", "Country", "Player"]]
        diplomats = [["Country", "Ambassador", "Country", "Ambassador"]]
        annotator = PredicateAnnotator(Index())
        nationalities = {(1, 0): "P27", (3, 2): "P27"}
        all_facts = {**nationalities, (0, 2): "P530", (2, 0): "P530"}
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=sports), nationalities)
        self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=diplomats), all_facts)
        self.assertEqual(annotator.annotate(rows, wiki="itwiki", header=sports), all_facts)

    def test_competition_results_do_not_turn_into_diplomatic_relations(self):
        class Index:
            def predicates(self, subject, target):
                return ("P530",) if {subject, target} in ({"Q1", "Q2"}, {"Q3", "Q4"}) else ()

        rows = [("Q1", "Q2", None, None, None), ("Q3", "Q4", None, None, None)]
        layouts = [
            [["Gold", "Silver", "Bronze", "Event", ""]],
            [["1", "2", "Team", "Pos.", "Points"]],
            [["Team 1 / Winner", "Team 2 / Loser", "Score", "Stage", "Date"],
             ["Country", "Country", "Score", "Stage", "Date"]],
            [["Location", "Nationality", "Race", "Winner", "Date"]],
        ]
        annotator = PredicateAnnotator(Index())
        for header in layouts:
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header), {})

        diplomats = [["Country", "Associated State", "Status", "Date", "Treaty"]]
        generic_pair = [["1", "2", "Country", "Date", "Treaty"]]
        for header in (diplomats, generic_pair):
            with self.subTest(header=header):
                self.assertEqual(annotator.annotate(rows, wiki="enwiki", header=header),
                                 {(0, 1): "P530", (1, 0): "P530"})

    def test_combined_and_standalone_export_same_birthplace_guard(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            snapshot = root / "items.bz2"
            index = root / "items.sqlite"
            wikipedia = root / "wiki.xml"
            entries = []
            pages = []
            wikitable = ['{| class="wikitable"', "! Name !! Hometown !! Birthplace"]
            for number in range(1, 4):
                name, home, birth = (f"{role} {number}" for role in ("Person", "Home", "Birth"))
                entries.extend([
                    item(f"Q{number}", {"enwiki": name},
                         {"P19": [statement(f"Q{number + 10}"), statement(f"Q{number + 20}")]}),
                    item(f"Q{number + 10}", {"enwiki": home}),
                    item(f"Q{number + 20}", {"enwiki": birth}),
                ])
                pages.extend((number + offset, text, "", None)
                             for offset, text in zip((0, 10, 20), (name, home, birth)))
                wikitable.extend(("|-", f"| [[{name}]] || [[{home}]] || [[{birth}]]"))
            wikitable.append("|}")
            write_wikipedia(wikipedia, [(100, "Roster", "\n".join(wikitable), None), *pages])
            write_snapshot(snapshot, entries)
            combined = root / "combined"
            for result in (cli("index", snapshot, index),
                           cli("run", "--complete-wiki", "--index", index, "--output", combined, wikipedia)):
                self.assertEqual(result.returncode, 0, result.stderr)

            table_id = "enwiki-100-1"
            table = json.loads((combined / "json" / f"{table_id}.json").read_text())
            table.pop("source")
            annotations = root / "annotations"
            annotations.mkdir()
            with gzip.open(annotations / "diz_100.json.gz", "wt", encoding="utf-8") as artifact:
                json.dump({"wiki": "enwiki", "tables": {table_id: table}}, artifact)
            cpa_path = root / "standalone.csv"
            semtab = root / "staged"
            for result in (script("mammotab_cpa.py", annotations, "--index", index, "--output", cpa_path, cwd=root),
                           script("mammotab_semtab.py", annotations, semtab, "--index", index, cwd=root)):
                self.assertEqual(result.returncode, 0, result.stderr)
            relative = "gt/CPA_mammotab_gt.csv"
            for path in (combined / relative, cpa_path, semtab / relative):
                with path.open(newline="", encoding="utf-8") as artifact:
                    self.assertEqual(list(csv.reader(artifact)), [[table_id, "0", "2", "P19"]])
