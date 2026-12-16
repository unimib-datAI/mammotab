import unittest
from unittest.mock import patch

import wikitextparser as wtp

from utilities.extraction import ExtractionOptions, extract_tables
from utilities.markup_recovery import has_residual_markup, reparse_truncated_table
from utilities.wikimedia_snapshots import WikipediaPage


def extract(rows, *, wrapped=True, wiki="enwiki", min_links=1):
    source = '{| class="wikitable"\n! Name !! Value\n|-\n' + rows + '\n|}'
    if wrapped:
        # A table inside a transclusion tag can be tokenized differently from
        # the same table in isolation, including the pipes inside citations.
        source = "<onlyinclude>\n" + source + "\n</onlyinclude>"
    page = WikipediaPage("7", "Example", source, None, "0")
    return list(extract_tables(page, wiki, ExtractionOptions(min_links=min_links)))


class MarkupRecoveryTests(unittest.TestCase):
    def test_marker_screen_is_literal_and_cell_local(self):
        for token in ("{{", "}}", "[[", "]]"):
            self.assertTrue(has_residual_markup("a" + token + "b"))
        for value in ("", "a[b]", "{2,3}", "[", "]", "}", "{", "[iə̯w]"):
            self.assertFalse(has_residual_markup(value))

    def test_preserves_known_parameters_without_inventing_wikilinks(self):
        rows = ("|[[Alpha]]\n|{{vb|PHI}}\n|-\n|[[Beta]]\n|{{lang|vi|iêu}} {{IPA|[iə̯w]}}\n|-\n"
                "|[[Gamma]]\n|{{Composition bar|34|51|hex={{party color|Example}}}}")
        (name, table), = extract(rows, min_links=3)
        self.assertEqual(name, "enwiki-7-1")
        self.assertEqual(table["text"][1:], [["Alpha", "PHI"], ["Beta", "iêu [iə̯w]"], ["Gamma", "34/51"]])
        self.assertEqual(table["link"][1:], [["Alpha", ""], ["Beta", ""], ["Gamma", ""]])
        self.assertEqual(table["target_col"], [0])

    def test_multiline_citation_does_not_consume_adjacent_cells(self):
        rows = ("|[[Alpha]]<ref>{{cite web\n|title=Do not display\n|url=https://example.com\n}}</ref>\n"
                "|12\n|-\n|[[Beta]]\n|<ref>{{Cite news |title=[[Other]]}}</ref>")
        (_, table), = extract(rows)
        self.assertEqual(table["text"], [["Name", "Value"], ["Alpha", "12"], ["Beta", ""]])
        self.assertEqual(table["link"][1:], [["Alpha", ""], ["Beta", ""]])
        self.assertEqual(table["cells"][1], ["Alpha", "Alpha", "12", ""])

    def test_recovered_prose_is_not_a_link_to_its_only_mentioned_article(self):
        rows = "|[[Alpha]] || Minnesota ([[Brooklyn Center, Minnesota|Brooklyn Center]])"
        (_, table), = extract(rows)
        self.assertEqual(table["text"][1], ["Alpha", "Minnesota (Brooklyn Center)"])
        self.assertEqual(table["link"][1], ["Alpha", ""])

    def test_style_template_never_becomes_a_label_or_a_link(self):
        rows = ('|rowspan=2 style="background:{{party color|Christian Democracy (Italy)}};" |1\n'
                '|[[Christian Democracy (Italy)|DC]]\n|-\n|[[Another party]]')
        (_, table), = extract(rows)
        self.assertEqual(table["text"][1:], [["1", "DC"], ["1", "Another party"]])
        self.assertEqual(table["link"][1:], [["", "Christian_Democracy_(Italy)"], ["", "Another_party"]])

    def test_does_not_strip_unproven_markers_or_join_literals(self):
        (_, table), = extract("|[[Alpha]]\n|<nowiki>PHI}}</nowiki>\n|-\n|[[Beta]]\n|x]]")
        self.assertEqual(table["text"][1:], [["Alpha", "PHI}}"], ["Beta", "x]]"]])
        self.assertEqual(table["link"][1:], [["Alpha", ""], ["Beta", ""]])
        self.assertEqual(extract("|[[Alpha]]\n|{{vb|PHI}}", min_links=2), [])

    def test_healthy_cells_and_other_editions_do_not_trigger_recovery(self):
        with patch("utilities.extraction.reparse_truncated_table") as check:
            (_, table), = extract("|[[Alpha|Name]]\n|{{nowrap|literal [1]}}", wrapped=False)
            self.assertEqual(table["text"][1], ["Name", "literal [1]"])
            self.assertEqual(table["link"][1], ["Alpha", ""])
            extract("|[[Alpha]]\n|{{vb|PHI}}", wiki="itwiki")
            check.assert_not_called()

    def test_no_repair_without_a_changed_parse(self):
        table, = wtp.parse('{| class="wikitable"\n| Literal }} || [[Article|Name]]\n|}').tables
        self.assertIsNone(reparse_truncated_table(table))

    def test_missing_colspan_pipe_realigns_text_and_links(self):
        source = """<onlyinclude>
{| class="wikitable"
!Qualification!!Date!!Host!!Vacancies!!Qualified
|-
|Host country
|colspan=2 {{n/a}}
|align=center|1
|{{wp|USA}}
|-
|[[Example]]
|2027
|[[Athens]]
|1
|[[Greece]]
|}
</onlyinclude>"""
        page = WikipediaPage("7", "Example", source, None, "0")
        (_, table), = extract_tables(page, "enwiki", ExtractionOptions(min_links=1))
        self.assertEqual(table["text"][1], ["Host country", "N/A", "N/A", "1", "USA"])
        self.assertEqual(table["link"][2], ["Example", "", "Athens", "", "Greece"])
        self.assertEqual(table["link"][1], [""] * 5)

    def test_missing_rowspan_requires_the_right_number_of_padded_rows(self):
        rows = "|rowspan=3\n|[[Alpha]]\n|-\n|[[Beta]]\n|-\n|[[Gamma]]\n|-\n|Regular || [[Delta]]"
        (_, table), = extract(rows, wrapped=False)
        self.assertEqual(table["text"][1:], [["", "Alpha"], ["", "Beta"], ["", "Gamma"], ["Regular", "Delta"]])
        self.assertEqual([r[1] for r in table["link"][1:]], ["Alpha", "Beta", "Gamma", "Delta"])
        (_, ambiguous), = extract(rows.replace("rowspan=3", "rowspan=4"), wrapped=False)
        self.assertEqual(ambiguous["text"][1][0], "rowspan=4")

    def test_explicit_blank_and_literal_span_text_do_not_count_as_missing_cells(self):
        rows = "|colspan=2 ||\n|-\n|colspan=2 example || [[Alpha]]\n|-\n|Regular || [[Beta]]"
        (_, table), = extract(rows, wrapped=False)
        self.assertEqual(table["text"][1:3], [["colspan=2", ""], ["colspan=2 example", "Alpha"]])

    def test_noinclude_reference_column_requires_proof_for_every_body_row(self):
        rows = ("<noinclude>!width = 10%|References & location</noinclude>\n|-\n|[[Alpha]]\n|A\n"
                "<noinclude>|<ref>Source</ref></noinclude>\n|-\n|[[Beta]]\n|B\n<noinclude>|</noinclude>")
        source = '{| class="wikitable"\n!Name!!Value\n' + rows + '\n|}'
        def result(text):
            page = WikipediaPage("7", "Example", text, None, "0")
            return next(extract_tables(page, "enwiki", ExtractionOptions(min_links=1)))[1]
        self.assertEqual(result(source)["text"],
                         [["Name", "Value", "References & location"], ["Alpha", "A", ""], ["Beta", "B", ""]])
        self.assertEqual(len(result(source.replace("<noinclude>|</noinclude>", ""))["text"][0]), 2)


if __name__ == "__main__":
    unittest.main()
