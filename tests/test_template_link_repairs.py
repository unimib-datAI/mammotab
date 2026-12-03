import unittest

from utilities.template_link_repairs import FOOTBALL_POSITION, PARTY_COLOR, template_link_repair


class TemplateLinkRepairTests(unittest.TestCase):
    def test_generic_football_positions_require_the_heading_and_visible_code(self):
        fixtures = [
            ("{{fb_position|GK}}", "GK", "P", "Goalkeeper (association football)"),
            ("{{Fb_position|DF}}", "df", "Pos.", "Defender (association football)"),
            ("{{Fb position|MF}}", "MF", "Position", "Midfielder"),
            ("{{fb position|FW}}", "FW", "Positions", "Forward (association football)"),
        ]
        for raw, text, heading, title in fixtures:
            with self.subTest(raw=raw, heading=heading):
                repair = template_link_repair(raw, text, heading)
                self.assertEqual(repair.kind, FOOTBALL_POSITION)
                self.assertEqual(repair.candidates, (title,))
                self.assertTrue(repair.corroborated)
                self.assertFalse(template_link_repair(raw, text, "Team").corroborated)
                self.assertFalse(template_link_repair(raw, f"{text}/CF", heading).corroborated)

    def test_specialized_positions_preserve_exact_rendered_targets_and_fragments(self):
        for code, target in (("CB", "Centre back"), ("FB", "Defender (association football)#Full_back"),
                             ("ST", "Forward (association football)#Striker"), ("CF", "Centre forward")):
            with self.subTest(code=code):
                raw = f"{{{{Fb_position|{code}}}}}"
                repair = template_link_repair(raw, code, "Position")
                self.assertEqual(repair.candidates, (target,))
                self.assertFalse(repair.corroborated)

    def test_verified_party_color_expansions_have_no_article_target(self):
        raw = "{{party_color|National_Party_(South_Africa)}}"
        repair = template_link_repair(raw, "NP", "Party")
        self.assertEqual(repair.kind, PARTY_COLOR)
        self.assertEqual(repair.candidates, ())
        self.assertFalse(repair.corroborated)

    def test_unverified_templates_or_arguments_are_ignored(self):
        targets = ["{{fb_position|GK|other}}", "{{FB_position|GK}}", "{{fb_position|GK}}#Fragment",
                   "{{fb_position|{{GK}}}}", "{{fb_position|Unknown}}", "{{party_color|National_Party}}",
                   "{{party_shortname|Parnellite_Home_Rule_League}}", "Midfielder#Positions"]
        for raw in targets:
            with self.subTest(raw=raw):
                self.assertIsNone(template_link_repair(raw, "", ""))
