import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.linked_cell_values import is_linked_round_of_season, is_linked_tournament_result, tournament_result_columns


class TournamentResultTests(unittest.TestCase):
    def test_result_links_require_the_header_year_and_a_linked_tournament(self):
        years = tournament_result_columns(('tournament', '1997 /  98', '1998/ 99', '1999/00', '2001–03'))
        self.assertEqual(years, {1: ('1997', '1998'), 2: ('1998', '1999'), 3: ('1999', '2000')})
        self.assertFalse(tournament_result_columns(('competition', '1997/98', '1998/99', '1999/00')))
        self.assertFalse(tournament_result_columns(('tournament', '1997/98', '1998/99')))
        self.assertTrue(is_linked_tournament_result('Z1', '2009_Davis_Cup', 'Davis_Cup', ('2009',)))
        self.assertFalse(is_linked_tournament_result('Z1', '2012 Fed Cup Europe/Africa Zone Group I – Pool D',
                                                     'Fed Cup', ('2012',)))
        self.assertTrue(is_linked_tournament_result('2R', '1989_Dubai_Classic', 'Asian_Classic', ('1989', '1990')))
        self.assertTrue(is_linked_tournament_result('RR', '2019 Six-red World Championship#Group A',
                                                    'Six-red World Championship', ('2019', '2020')))
        self.assertTrue(is_linked_tournament_result('3R', '2020 Championship League (June 2020)#Final group',
                                                    'Championship League', ('2019', '2020')))
        self.assertFalse(is_linked_tournament_result('RR', '2019 Six-red World Championship Group A#Group A',
                                                     'Six-red World Championship', ('2019', '2020')))
        self.assertFalse(is_linked_tournament_result('PO', '2009_Davis_Cup', 'Davis_Cup', ('2010',)))
        self.assertFalse(is_linked_tournament_result('PO', '2009_Davis_Cup', 'Davis_Cup#Results', ('2009',)))

    def test_round_of_season_requires_the_exact_link_in_the_season_column(self):
        season = '2026–27 Polish Cup'
        types = ('Q27020041',)
        self.assertTrue(is_linked_round_of_season('First round', f'{season}#First round', season, types))
        self.assertFalse(is_linked_round_of_season('First round', f'{season}#First round', '2026–27 Ekstraklasa', types))
        self.assertFalse(is_linked_round_of_season('First round', f'{season} First round', season, types))
        self.assertFalse(is_linked_round_of_season('First round', f'{season}#First round', season, ('Q2089242',)))

    def test_result_links_keep_text_and_leave_edition_properties_out_of_cpa(self):
        source = '''{| class="wikitable"
! Tournament !! 1997 / 98 !! 1998/99 !! 1999/00
|-
| [[Open Cup]] || [[1997 Open Cup|1R]] || [[1998 Open Cup|SF]] || [[1999 Open Cup|W]]
|-
| [[Spring Cup]] || [[1998 Spring Cup|—]] || [[1999 Spring Cup|2R]] || [[1999 Spring Cup]]
|-
| [[Autumn Cup]] || [[1999 Autumn Cup|3R]] || [[1998 Open Cup|QF]] || [[2000 Autumn Cup]]
|}
'''
        titles = ('Open Cup', 'Spring Cup', 'Autumn Cup', '1997 Open Cup', '1998 Open Cup', '1999 Open Cup',
                  '1998 Spring Cup', '1999 Spring Cup', '1999 Autumn Cup', '2000 Autumn Cup')
        pages = [(100, 'Player results', source, None)] + [(number, name, '', None) for number, name in enumerate(titles, 1)]
        parent = (None, None, None, 'Q1', 'Q1', 'Q1', 'Q2', 'Q2', 'Q3', 'Q3')
        entities = [item(f'Q{number}', {'enwiki': name}, {'P361': [statement(event)]} if event else {})
                    for number, (name, event) in enumerate(zip(titles, parent, strict=True), 1)]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            wiki, data, index, output = (root / name for name in ('wiki.xml', 'items.bz2', 'index.sqlite', 'data'))
            write_wikipedia(wiki, pages)
            write_snapshot(data, entities)
            result = cli('index', data, index)
            self.assertEqual(result.returncode, 0, result.stderr)
            result = cli('run', '--complete-wiki', '--index', index, '--output', output, wiki)
            self.assertEqual(result.returncode, 0, result.stderr)
            name = 'enwiki-100-1'
            table = json.loads((output / 'json' / f'{name}.json').read_text())
            self.assertEqual(table['entity'][1:], [['Q1', '', '', ''], ['Q2', '', '', 'Q8'], ['Q3', 'Q9', '', 'Q10']])
            self.assertEqual(table['text'][1][1:], ['1R', 'SF', 'W'])
            self.assertEqual(table['link'][1][1:], ['1997_Open_Cup', '1998_Open_Cup', '1999_Open_Cup'])
            cpa = read_csv(output / 'gt/CPA_mammotab_gt.csv')
            self.assertNotIn([name, '1', '0', 'P361'], cpa)
            self.assertIn([name, '3', '0', 'P361'], cpa)
