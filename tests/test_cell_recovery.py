import unittest

from utilities.archived_annotations import restore_link_text
from utilities.column_headings import align_projected_headings
from utilities.utils import clean_cell


class LostLabelTests(unittest.TestCase):
    def test_literal_and_formatted_labels(self):
        for markup, value in [
            ('[[Quotation mark|"]]', '"'), ('[["]]', '"'),
            ('[[Bracket|<nowiki>[</nowiki>]]', '['), ('[[Bracket|<nowiki>]</nowiki>]]', ']'),
            ('[[Bitwise operations in C#Left shift &lt;&lt;|Left bit shift]]', 'Left bit shift'),
            ('[[Election|{{small|Constituent}}<BR>{{small|(1990)}}]]', 'Constituent (1990)'),
            ('[[NMDA receptor|{{abbr|NMDA|receptor}}<br />({{abbr|PCP2|site}})]]', 'NMDA (PCP2)'),
            ('<span class="locality>[[Lom Municipality (Norway)|Lom]]</span>', 'Lom'),
            ('[[Robot Face|<I°_°I>]]', '<I°_°I>'),
            ('{{rint|toronto|bus}}<br>[[Toronto Transit Commission|TTC]]', 'TTC'),
            ('A text]<[https://example.test/x /ref]>', 'A text'),
        ]:
            with self.subTest(markup=markup):
                self.assertEqual(' '.join(clean_cell(markup).split()), value)

    def test_no_invented_label(self):
        self.assertEqual(clean_cell('[[Example|{{unknown|invisible}}]]'), '')
        self.assertEqual(clean_cell('[[Example|]]'), '')
        self.assertEqual(clean_cell(''), '')
        self.assertEqual(clean_cell('[[A|normal]]'), 'normal')

    def test_archived_text_mirrors_and_stale_guard(self):
        t = dict(header=[['symbol']], text=[['symbol'], ['']], link=[[''], ['Bracket']],
                 entity=[[''], ['Q1']])
        planned = [(0, 0, '', 'Q1', 'Bracket', '[[Bracket|<nowiki>]</nowiki>]]')]
        restore_link_text(t, planned)
        self.assertEqual(t['cells'][1], [']', 'Bracket'])
        self.assertEqual(t['col_by_row'], {'0': [']']})
        with self.assertRaises(ValueError):
            restore_link_text(t, planned)

    def test_partial_rank_section_keeps_explicit_rank_rows(self):
        t = dict(source=dict(wiki='enwiki', page_id='57920068'), header=[['Rank','Player']],
                 text=[['Rank','Player'],['1','First'],['2=','One'],['Two','Club'],['Three','Club']])
        self.assertTrue(align_projected_headings(t))
        self.assertEqual(t['header'], [['Player', 'Club']])
        self.assertEqual(t['row_header_overrides'], {'0': ['Rank','Player'], '1': ['Rank','Player']})
        self.assertFalse(align_projected_headings(t))
