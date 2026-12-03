import unittest

from utilities.magic_pipe_links import (
    magic_pipe_matches, magic_pipe_release_matches, magic_pipe_release_row, magic_pipe_role, parse_magic_pipe_link,
    recover_magic_pipe_link,
)


GAMES = [["Name", "Release Date", "Publisher", "Stated Compatibility"]]
RACE = [["Team", "Car", "Engine", "", "Drivers", "Rounds"], ["GT3"] * 6]


class MagicPipeLinkTests(unittest.TestCase):
    def test_exact_checkpoint_text_and_alias(self):
        link = "A_Question_of_Sport_(video_game){{!}}A_Question_of_Sport"
        repair = recover_magic_pipe_link(link, "A Question of Sport (video game)A Question of Sport")
        self.assertEqual((repair.title, repair.alias), ("A Question of Sport (video game)", "A Question of Sport"))
        self.assertIsNone(recover_magic_pipe_link(link, "A Question of Sport"))
        self.assertIsNone(recover_magic_pipe_link(link, "A Question of Sport (video game) A Question of Sport"))
        self.assertEqual(recover_magic_pipe_link("Adventure_{{!}}Adventure", "Adventure Adventure").alias, "Adventure")

    def test_rejects_pipe_expansions_that_are_not_literal_single_links(self):
        for raw in (
            "Target|Display", "Target{{!}}Foo{{!}}Bar", "Target{{!}}Display|Second label", "Target{{!}}",
            "{{!}}Alias", "Template:Target{{!}}Alias", "Target#Section{{!}}Alias", "Target%23Section{{!}}Alias",
            "Target{{ ! }}Alias", "Targ{{ndash}}et{{!}}Alias", "Target{{!}}[[Other]]", "Target{{!}}''Alias''",
            "Target{{!}}A&amp;B", "Target{{!}}Alias\nSecond line",
        ):
            with self.subTest(raw=raw):
                self.assertIsNone(parse_magic_pipe_link(raw))

    def test_uses_other_headings_and_article_scope_to_prove_the_role(self):
        self.assertEqual(magic_pipe_role(GAMES, 0, "List of Acorn Electron games"), "video_game")
        self.assertEqual(magic_pipe_role(GAMES, 0, "List of Amiga games"), "video_game")
        self.assertIsNone(magic_pipe_role(GAMES, 2, "List of Acorn Electron games"))
        self.assertIsNone(magic_pipe_role(GAMES, 0, "List of software publishers"))
        self.assertIsNone(magic_pipe_role([["Name", "Country"]], 0, "List of role-playing games"))
        self.assertEqual(magic_pipe_role(RACE, 4, "2026 GT Winter Series"), "racing_driver")
        self.assertIsNone(magic_pipe_role(RACE, 1, "2026 GT Winter Series"))
        self.assertIsNone(magic_pipe_role([RACE[-1]], 4, "2026 GT Winter Series"))
        self.assertIsNone(magic_pipe_role(RACE, 4, "List of engines"))

    def test_video_game_annotations_require_both_type_and_exact_identity(self):
        for raw, method, types, names, expected in (
            ("A_Question_of_Sport_(video_game){{!}}A_Question_of_Sport", "title", ("Q7889",), (), True),
            ("Adventure_{{!}}Adventure", "title", (), ("Adventure",), False),
            ("Frenzy{{!}}Frenzy", "title", ("Q11424",), ("Frenzy",), False),
            ("Arcadians_(video_game){{!}}Arcadians", "redirect", ("Q5",), ("Nick Pelling",), False),
            ("Galaga{{!}}Zalaga", "title", ("Q7889",), ("Galaga", "Zalaga"), False),
            ("Bumble_Bee_(video_game){{!}}Bumble_Bee", "title", ("Q7889",), ("Lady Bug", "Bumble Bee"), False),
            ("Stix_(video_game){{!}}Stix", "redirect", ("Q7889",), ("Qix",), False),
            ("Hostages_(video_game){{!}}Hostages", "redirect", ("Q7889",), ("Hostages", "Rescue: The Embassy Mission"), True),
            ("Tales_of_the_Arabian_Nights{{!}}Tales_of_the_Arabian_Nights", "redirect", ("Q7725634",), (), False),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(magic_pipe_matches(parse_magic_pipe_link(raw), "video_game",
                                                    method=method, types=types, names=names), expected)

    def test_racer_needs_full_name_and_occupation(self):
        link = parse_magic_pipe_link("Milos_Pavlovic_(racing_driver){{!}}Milos_Pavlovic")
        evidence = {"method": "redirect", "types": ("Q5",), "names": ("Miloš Pavlović",),
                    "occupations": ("Q10349745",)}
        self.assertTrue(magic_pipe_matches(link, "racing_driver", **evidence))
        self.assertFalse(magic_pipe_matches(link, "racing_driver", **(evidence | {"occupations": ()})))
        self.assertFalse(magic_pipe_matches(link, "racing_driver", **(evidence | {"names": ("Ivan Pavlović",)})))
        self.assertFalse(magic_pipe_matches(link, None, **evidence))

    def test_release_evidence_requires_the_title_exact_platform_and_publisher(self):
        source = "List of Acorn Electron games"
        star_wars = parse_magic_pipe_link("Star_Wars_{{!}}Star_Wars")
        release = magic_pipe_release_row(GAMES, 0, source, ["Star Wars", "1988", "Domark", "BBC/Electron"])
        self.assertEqual(release.platform_title, "Acorn Electron")
        evidence = {"label": "Star Wars", "types": ("Q7889",), "platform_names": ("Acorn Electron", "Electron"),
                    "publisher_names": ("Domark Software", "Domark"), "on_platform": True}
        self.assertTrue(magic_pipe_release_matches(star_wars, release, **evidence))
        for additions in ({"publisher_names": ("Lucasfilm Games",)}, {"on_platform": False},
                          {"platform_names": ("Nintendo Entertainment System",)}, {"types": ("Q431289",)},
                          {"label": "Star Wars: The Arcade Game"}):
            with self.subTest(additions=additions):
                self.assertFalse(magic_pipe_release_matches(star_wars, release, **(evidence | additions)))

    def test_co_mark_and_unverifiable_release_context(self):
        source = "List of Acorn Electron games"
        exile = parse_magic_pipe_link("Exile_{{!}}Exile")
        row = ["Exile", "1988", "Superior/Acornsoft", "Acorn Electron"]
        release = magic_pipe_release_row(GAMES, 0, source, row)
        evidence = {"label": "Exile", "types": ("Q7889",), "platform_names": ("Acorn Electron",),
                    "publisher_names": ("Superior Software",), "on_platform": True}
        self.assertTrue(magic_pipe_release_matches(exile, release, **evidence))
        publisher_is_another_role = [["Name", "Release Date", "Developer", "Stated Compatibility"]]
        self.assertIsNone(magic_pipe_release_row(publisher_is_another_role, 0, source, row))
        self.assertIsNone(magic_pipe_release_row(GAMES, 0, source, [*row[:2], "", row[3]]))
        mismatched_platform = magic_pipe_release_row(GAMES, 0, source, [*row[:3], "BBC Micro"])
        self.assertFalse(magic_pipe_release_matches(exile, mismatched_platform, **evidence))

        # A separate release of Adventure is legitimate for Atari, but is not the Micro Power game.
        adventure = parse_magic_pipe_link("Adventure_{{!}}Adventure")
        acorn = magic_pipe_release_row(GAMES, 0, source, ["Adventure", "1984", "Micro Power", "Acorn Electron"])
        atari = magic_pipe_release_row(GAMES, 0, "List of Atari 2600 games",
                                      ["Adventure", "1980", "Atari, Inc.", "Atari 2600"])
        atari_claims = {"label": "Adventure", "types": ("Q7889",), "platform_names": ("Atari 2600",),
                        "publisher_names": ("Atari, Inc.",), "on_platform": True}
        self.assertTrue(magic_pipe_release_matches(adventure, atari, **atari_claims))
        self.assertFalse(magic_pipe_release_matches(adventure, acorn, **atari_claims))
