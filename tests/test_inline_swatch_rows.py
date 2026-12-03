import unittest
from types import SimpleNamespace

import wikitextparser as wtp

from utilities.inline_swatch_rows import reparse_inline_swatch_rows


RESULTS = """{| class="wikitable"
! scope="col" | District
! scope="col" colspan="2" | Prior
! scope="col" colspan="2" | Current
! scope="col" | Candidate
|-
| [[Brecon district|Brecon]]|| style="background:{{party color|Conservative Party}};" | || [[Conservative Party|Con]]
| style="background:{{party color|Liberal Democrats}};" |
| [[Liberal Democrats|LD]]
| [[David Chadwick (politician)|David Chadwick]]
|-
| [[Caerfyrddin district|Caerfyrddin]]|| style="background:{{party color|Conservative Party}};" | || [[Conservative Party|Con]]
| style="background:{{party color|Plaid Cymru}};" |
| [[Plaid Cymru|PC]]
| [[Ann Davies (politician)|Ann Davies]]
|}"""


def without_parsed_cells(source, omitted):
    original_rows = source.cells(span=False)
    rows = [original_rows[0]]
    rows.extend([cell for col, cell in enumerate(row) if col not in omitted] for row in original_rows[1:])
    return SimpleNamespace(string=source.string, span=source.span, cells=lambda span: rows)


class InlineSwatchRowsTests(unittest.TestCase):
    def test_isolated_parser_restores_authored_party_cells_and_preserves_links(self):
        table, = wtp.parse(RESULTS).tables
        fallback = reparse_inline_swatch_rows(without_parsed_cells(table, (1, 2)))
        self.assertIsNotNone(fallback)
        self.assertEqual(fallback.string, table.string)
        self.assertEqual(fallback.data(span=False)[1], [
            "[[Brecon district|Brecon]]", "", "[[Conservative Party|Con]]", "", "[[Liberal Democrats|LD]]",
            "[[David Chadwick (politician)|David Chadwick]]",
        ])
        self.assertEqual(fallback.data(span=False)[2][3:], ["", "[[Plaid Cymru|PC]]", "[[Ann Davies (politician)|Ann Davies]]"])

    def test_preserves_valid_styles_escapes_and_already_aligned_tables(self):
        unchanged = (
            RESULTS.replace("party color|Conservative Party", "party color|Other party"),
            RESULTS.replace("Conservative Party|Con", "Conservative Party|Con &#124; previous"),
            RESULTS.replace(';" | ||', ';" | text ||'),
            RESULTS.replace('style="background:', 'title="Background" style="background:'),
        )
        table, = wtp.parse(RESULTS).tables
        self.assertIsNone(reparse_inline_swatch_rows(table))
        self.assertIsNone(reparse_inline_swatch_rows(without_parsed_cells(table, (3, 4))))
        for raw in unchanged:
            with self.subTest(raw=raw):
                variant, = wtp.parse(raw).tables
                self.assertIsNone(reparse_inline_swatch_rows(without_parsed_cells(variant, (1, 2))))

    def test_comment_cannot_add_a_candidate_row(self):
        raw = RESULTS.replace("|}", "<!--\n" + "\n".join(RESULTS.splitlines()[6:10]) + "\n-->\n|}")
        table, = wtp.parse(raw).tables
        self.assertIsNone(reparse_inline_swatch_rows(without_parsed_cells(table, (1, 2))))
