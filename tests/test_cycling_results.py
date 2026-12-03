import json
from pathlib import Path
import tempfile
import unittest

from test_offline_index import cli, item, statement, write_snapshot
from test_offline_pipeline import read_csv, write_wikipedia


class CyclingResultTests(unittest.TestCase):
    def test_roster_status_codes_keep_the_link_without_voting_as_the_whole_race(self):
        rows = (
            ("Alpha", "2024 Example Tour#Stage 4", "DNS-4"),
            ("Beta", "2024 Example Tour#Stage 5", "OTL-5"),
            ("Gamma", "2024 Example Tour#Prologue", "DNS-P"),
        )
        controls = (
            ("Delta", "2024 Example Tour#Stage 5", "DNS-4"),
            ("Epsilon", "Another race#Stage 4", "DNF-4"),
            ("Zeta", "2024 Example Tour#Stage 4", "Stage 4"),
            ("Eta", "Named stage", "Prologue"),
        )

        def table(records):
            body = ''.join(f'|-\n| [[{rider}]] || [[{link}|{label}]]\n' for rider, link, label in records)
            return '{| class="wikitable"\n! Name !! Pos.\n' + body + '|}\n'

        riders = [(person, f'Q{number}') for number, (person, _, _) in enumerate(rows + controls, 1)]
        pages = [(number, name, '', None) for number, (name, _) in enumerate(riders, 1)]
        pages.extend((
            (100, 'List of teams and cyclists in the 2024 Example Tour', table(rows) + table(controls), None),
            (101, '2024 Example Tour', '', None),
            (102, 'Another race', '', None),
            (103, 'Named stage', '', None),
        ))
        entities = [item(qid, {'enwiki': name}) for name, qid in riders]
        entities.extend((
            item('Q101', {'enwiki': '2024 Example Tour'}, {'P710': [statement(qid) for _, qid in riders[:3]]}),
            item('Q102', {'enwiki': 'Another race'}),
            item('Q103', {'enwiki': 'Named stage'}),
        ))
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            wiki, snapshot, index, output = (root / name for name in ('wiki.xml', 'items.bz2', 'index.sqlite', 'data'))
            write_wikipedia(wiki, pages)
            write_snapshot(snapshot, entities)
            indexed = cli('index', snapshot, index)
            self.assertEqual(indexed.returncode, 0, indexed.stderr)
            exported = cli('run', '--complete-wiki', '--index', index, '--output', output, wiki)
            self.assertEqual(exported.returncode, 0, exported.stderr)

            corrected_id = 'enwiki-100-1'
            corrected = json.loads((output / 'json' / f'{corrected_id}.json').read_text())
            self.assertEqual([row[1] for row in corrected['text'][1:]], [label for _, _, label in rows])
            self.assertEqual([row[1] for row in corrected['link'][1:]], [link.replace(' ', '_') for _, link, _ in rows])
            self.assertEqual([row[1] for row in corrected['link_status'][1:]], ['unresolved'] * 3)
            self.assertEqual([row[1] for row in corrected['entity'][1:]], [''] * 3)
            self.assertTrue(all(row[0] != corrected_id for row in read_csv(output / 'gt/CPA_mammotab_gt.csv')))
            cea = read_csv(output / 'gt/CEA_mammotab_gt.csv')
            self.assertTrue(all([corrected_id, str(row), '1', 'UNKNOWN'] in cea for row in range(3)))

            controls_table = json.loads((output / 'json' / 'enwiki-100-2.json').read_text())
            self.assertEqual([row[1] for row in controls_table['entity'][1:]], ['Q101', 'Q102', 'Q101', 'Q103'])
