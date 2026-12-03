import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia
from utilities.linked_cell_values import (
    annual_sport_result_columns, is_linked_annual_sport_result, is_linked_olympic_calendar_mark,
    olympic_calendar_columns,
)


class LinkedResultGridTests(unittest.TestCase):
    def test_headerless_labels_need_unlinked_calendar_year_cells(self):
        labels = ('Tournament', 'BWF Tour', 'BWF Tour', 'BWF Tour')
        years = ('Tournament', '2018', '2019', '2020')
        blank = ('',) * 4
        sport, columns = annual_sport_result_columns(blank, (labels, years), (blank, blank))
        self.assertEqual((sport, columns), ('Q7291', {1: ('2018',), 2: ('2019',), 3: ('2020',)}))
        group_links = ('', '', '', 'BWF_Tour')
        year_links = ('', '', '', '2020_BWF_Tour')
        self.assertEqual(annual_sport_result_columns(blank, (labels, years), (group_links, year_links)),
                         (sport, columns))
        self.assertFalse(annual_sport_result_columns(blank, (labels, years), (blank, ('', '2018', '', '')))[1])

    def test_badminton_codes_require_matching_year_and_declared_sport(self):
        def types(qid):
            return ('Q18608583',) if qid == 'Q1' else ('Q57733494',)

        def sports(qid):
            return ('Q7291',) if qid in {'Q1', 'Q2'} else ('Q2736',)

        title = 'Badminton_at_the_2015_SEA_Games_–_Men\'s_team'

        def is_result(text, link=title, edition='Q2'):
            return is_linked_annual_sport_result(text, link, ('2015',), 'Q7291', 'Q1', edition,
                                                 types=types, sports=sports)

        self.assertTrue(is_result('G'))
        self.assertFalse(is_result('2015 SEA Games'))
        self.assertFalse(is_result('G', title.replace('2015', '2016')))
        self.assertFalse(is_result('G', edition='Q3'))

    def test_olympic_marker_needs_calendar_headers_and_a_matching_discipline(self):
        header = (('Date', 'September', 'October'), ('Date', '30th   Fri', '1st   Sat'))
        source = '1988 Summer Olympics'
        host, columns = olympic_calendar_columns(header, source)
        self.assertEqual(columns, {1, 2})
        self.assertEqual(olympic_calendar_columns(header, 'Archery at the ' + source), ('', set()))
        sport = 'Fencing_at_the_1988_Summer_Olympics'
        event = sport + "_–_Men's_team_épée"
        self.assertTrue(is_linked_olympic_calendar_mark('●', event, sport, host))
        self.assertTrue(is_linked_olympic_calendar_mark('●', sport + "#Men's team épée", sport, host))
        self.assertFalse(is_linked_olympic_calendar_mark("Men's team épée", event, sport, host))
        self.assertFalse(is_linked_olympic_calendar_mark('●', event, sport.replace('Fencing', 'Judo'), host))

    def test_cycling_value_keeps_wikilink_and_no_longer_votes_for_edition_cpa(self):
        source = '''{| class="wikitable"
! Monuments !! 2018 !! 2019 !! 2020
|-
| [[Open Race]] || [[2018 Open Race|145]] || [[2019 Open Race|DNF-8]] || [[2020 Open Race]]
|-
| [[Spring Race]] || [[2018 Spring Race|—]] || [[2019 Spring Race|9]] || [[2020 Spring Race]]
|-
| [[Autumn Race]] || [[2018 Autumn Race|2]] || [[2019 Autumn Race|100]] || [[2020 Autumn Race]]
|}
'''
        race_names = ('Open Race', 'Spring Race', 'Autumn Race')
        races = [(i, name, None) for i, name in enumerate(race_names, 1)]
        editions = [(year * 10 + parent, f'{year} {name}', f'Q{parent}')
                    for year in (2018, 2019, 2020) for parent, name in enumerate(race_names, 1)]
        pages = [(100, 'Cycling results', source, None)] + [(number, name, '', None) for number, name, _ in races + editions]
        entities = [
            item(f'Q{number}', {'enwiki': name}, {
                'P31': [statement(parent or 'Q2912397')], 'P641': [statement('Q3609')],
            })
            for number, name, parent in races + editions
        ]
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
            self.assertEqual(table['entity'][1:], [['Q1', '', '', 'Q20201'], ['Q2', '', '', 'Q20202'],
                                                    ['Q3', '', '', 'Q20203']])
            self.assertEqual(table['text'][1][1:3], ['145', 'DNF-8'])
            self.assertEqual(table['link'][1][1:3], ['2018_Open_Race', '2019_Open_Race'])
            self.assertEqual(table['link_status'][1][1:3], ['unresolved', 'unresolved'])
            cpa = read_csv(output / 'gt/CPA_mammotab_gt.csv')
            self.assertNotIn([name, '1', '0', 'P31'], cpa)
            self.assertIn([name, '3', '0', 'P31'], cpa)
