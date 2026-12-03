"""Exercise precise extraction of article links displayed beside icons."""

import unittest
from unittest.mock import patch

from utilities.decorative_file_links import may_have_decorative_file
from utilities.extraction import ExtractionOptions, extract_tables
from utilities.wikimedia_snapshots import WikipediaPage


def extract(headers, rows, min_links=0):
    text = ['{| class="wikitable"', '! ' + ' !! '.join(headers)]
    for row in rows:
        text.extend(['|-', '| ' + ' || '.join(row)])
    text.append('|}')
    page = WikipediaPage('123', 'Fixture', '\n'.join(text), None, '0')
    return next(extract_tables(page, 'enwiki', ExtractionOptions(min_links=min_links)))[1]


class DecorativeFileLinkTests(unittest.TestCase):
    def test_prefilter_accepts_alias_case_and_whitespace(self):
        for raw in ('[[File:Icon.svg|12px]]', '[[image :Icon.svg|x18px]]', '[[\n Image\t:Icon.svg|18px]]',
                    '[[File:My Icon.svg\n |\t20X18PX\n ]]'):
            with self.subTest(raw=raw):
                self.assertTrue(may_have_decorative_file(raw))
        for raw in ('[[:File:Icon.svg|12px]]', '[[File:Icon.svg|12px|caption]]', '[[Image:Icon.svg|thumb]]',
                    '[[File:{{Icon}}|12px]]', '[[File: \n |12px]]', '[[File:Icon.svg|thumb|12px]]'):
            with self.subTest(raw=raw):
                self.assertFalse(may_have_decorative_file(raw))

    def test_size_only_images_preserve_the_label_and_recover_three_article_links(self):
        raw = [('[[File:Icon.svg|12px]] [[Rome]]',),
               ('[[Image:Icon.svg|x18px]] [[Naples]]',),
               ('[[File:Icon.svg|20x18px]] [[Image:Other.svg|18px]] [[Bari]]',)]
        result = extract(('Locale',), raw, min_links=3)
        self.assertEqual(result['link'][1:], [['Rome'], ['Naples'], ['Bari']])
        self.assertEqual(result['text'][1:], result['link'][1:])
        self.assertEqual(result['target_col'], [0])

    def test_heading_guard_preserves_team_parent_and_unclassified_mentions(self):
        media = '[[File:Club.svg|22px]] [[Hokkaido Consadole Sapporo|Consadole]]'
        rows = [('[[File:Crest.svg|22px]] [[All Souls College, Oxford|All Souls College]]', media, media)]
        table = extract(('College (with arms and scarf colours)', 'Team', 'Name'), rows)
        self.assertEqual(table['link'][1], ['All_Souls_College,_Oxford', '', ''])

    def test_caption_alt_redirect_qualifiers_and_explicit_file_links_are_not_icons(self):
        sources = [
            '[[:File:Icon.svg|12px]] [[Rome]]',
            '[[File:Icon.svg|thumb|Visible caption]] [[Rome]]',
            '[[File:Icon.svg|thumb|[[Visible caption]]]] [[Rome]]',
            '[[File:Icon.svg|18px|Example tooltip]] [[Rome]]',
            '[[File:Icon.svg|18px|alt=Example icon]] [[Rome]]',
            '[[File:Icon.svg|18px|link=Another article]] [[Rome]]',
            '[[File:Icon.svg]] [[Rome]]',
            '[[File:Icon.svg|18px]] [[Rome]] and Milan',
            '[[File:Icon.svg|18px]] [[Rome]] ([[Milan]])',
            '[[File:Icon.svg|18px]] [[Rome#History|Rome]]',
            '[[File:Icon.svg|18px]] [[Category%3ARome|Rome]]',
            '[[File:Icon.svg|18px]] Rome {{opaque|[[Paris|Rome]]}}',
            '[[File:Icon.svg|18px]]',
        ]
        table = extract(('Home City', 'Control'), [(source, '[[Spain]]') for source in sources])
        self.assertEqual(table['link'][1:], [['', 'Spain']] * len(sources))

    def test_unrelated_locality_and_whitespace_normalization_keep_working(self):
        table = extract(('Location', 'Religious   group'), [
            ('[[Manchester]] {{small|([[Bradford, Manchester|Bradford]])}}', '[[FILE:Icon.svg|20px]] [[Islam]]'),
        ])
        self.assertEqual(table['link'][1], ['Manchester', 'Islam'])

    def test_standalone_link_pipes_are_cell_text_not_attributes(self):
        markup = '''{| class="wikitable"
! Team !! Home City !! Sport !! Score
|-
|[[Club Trouville|Trouville]]
|[[File:City.svg|15px]] [[Montevideo]]
|[[File:Sport.svg|25px]] [[Sailing]]
| 3
|-
|[[Urupan Basketball Club|Urupan]]
|[[File:Flag.svg|15px]] [[Pando, Uruguay|Pando]]
| style="text-align: left" | [[Association football|Football]]
|Polideportivo del [[Estadio Gran Parque Central|Gran Parque Central]]
|}
'''
        page = WikipediaPage('123', 'Fixture', markup, None, '0')
        truncated = [
            ['Team', 'Home City', 'Sport', 'Score'],
            ['Trouville]]', '15px]] [[Montevideo]]', '25px]] [[Sailing]]', '3'],
            ['Urupan]]', '15px]] [[Pando, Uruguay|Pando]]', '[[Association football|Football]]', 'Gran Parque Central]]'],
        ]
        with patch('wikitextparser.Table.data', return_value=truncated):
            _, table = next(extract_tables(page, 'enwiki', ExtractionOptions(min_links=0)))
        self.assertEqual(table['text'][1:], [['Trouville', 'Montevideo', 'Sailing', '3'],
                                              ['Urupan', 'Pando', 'Football', 'Polideportivo del Gran Parque Central']])
        self.assertEqual(table['link'][1:], [['Club_Trouville', 'Montevideo', 'Sailing', ''],
                                              ['Urupan_Basketball_Club', 'Pando,_Uruguay', 'Association_football', '']])


if __name__ == '__main__':
    unittest.main()
