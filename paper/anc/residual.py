"""Audit four preselected role flags and the use of country_topic in P17.

    python3 residual.py
    python3 residual.py --archive DATASET.zip --index WIKIDATA.sqlite

The default recomputes residual.json from residual.tsv. With both inputs,
select relevant assignments from the two task files, read the matching JSON
records, query graph edges, then check every TSV row. No generator imports.
Use --export DIR with both inputs to write a fresh pair of files there.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
import sqlite3
import unicodedata
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SEASON = 'Q27020041'
TOPIC = 'country_topic'
VENUE = {'P115', 'P1830', 'P466', 'P127'}
EXCLUDED = set("""
    row_p495 row_p115 row_p131 row_p179 column_repeat reviewed_unlinked
    row_p452 row_p400_p123 row_p8031 row_party_color economy_country
    election_state municipal_venue column_evidence llm basketball_guard reviewed_link
""".split())
FIELDS = ('category', 'table', 'left', 'right', 'label', 'rows', 'covered',
          'distinct', 'votes', 'without_topic', 'votes_without_topic')


def key(s):
    return unicodedata.normalize('NFC', ' '.join(s.split())).casefold()


def role(table, left, right, label):
    """Apply heading and value screens to *retained* labels only."""
    header = table['header']
    if label == 'P17':
        return TOPIC
    if not header:
        return None
    cols = [[key(x) for x in col if x.strip()] for col in zip(*header)]
    names = [col[-1] if col else '' for col in cols]
    paths = [' '.join(col) for col in cols]
    a = names[left]
    if label == SEASON:
        if a in {'round', 'phase', 'stage', 'group'}:
            values = {key(row[left]) for row in table['text'][len(header):]}
            values -= {'', '-', '—', '−', 'n/a', 'none'}
            phase = r'group [a-z0-9]|group stage|round (?:of )?[0-9]+|(?:quarter|semi)[ -]?finals?|finals?|qf|sf'
            if len(values) >= 2 and all(re.fullmatch(phase, v) for v in values):
                return 'cta_phase_season'
        return None
    b = names[right]
    if label == 'P36' and not re.search(r'\bcapital\b', paths[right]):
        if ((b == 'host city' and a in {'country', 'host country', 'host nation'})
                or (b == 'largest city' and a in {'country', 'state', 'province', 'region'})):
            return 'cpa_capital_role'
    if (label == 'P27' and b in {'country of birth', 'birth country'}
            and not re.search('citizenship|nationality', paths[right])):
        return 'cpa_citizenship_role'
    if label in VENUE:
        team, site = (a, b) if label in {'P115', 'P1830'} else (b, a)
        explicit = (r'\b(?:owns?|owned|owners?|ownership|proprietors?|transfers?|purchases?|sales?|'
                    r'acquisitions?|tenants?|home ground|home stadium|home venue)\b')
        if (team in {'opponent', 'opponents', 'opposition', 'versus', 'vrs', 'opposition side'}
                and site in {'venue', 'stadium', 'site/stadium', 'ground', 'arena', 'location'}
                and {'date', 'date and time', 'year', 'season', 'date of debut'}.intersection(names)
                and {'score', 'final score', 'result', 'match result'}.intersection(names)
                and not any(re.search(explicit, p) for p in paths)):
            return 'cpa_match_venue'
    return None


def measure(table, left, right, label, db):
    category = role(table, left, right, label)
    if not category:
        return None
    start = len(table['header'])
    entities = table['entity'][start:]
    if label == SEASON:
        if table['col_type_perfect'][left] != label:
            raise ValueError('JSON and CTA label disagree')
        direct = sum(label in row[left] for row in table['types'][start:])
        items = {row[left] for row in entities if row[left].startswith('Q')}
        return category, len(entities), direct, len(items), '', '', ''
    count = 0
    pairs, retained = set(), set()
    seen_topic = False
    for items, states in zip(entities, table['link_status'][start:], strict=True):
        if any(states[j] in EXCLUDED or not items[j].startswith('Q') for j in (left, right)):
            continue
        count += 1
        pair = int(items[left][1:]), int(items[right][1:])
        pairs.add(pair)
        if TOPIC in (states[left], states[right]):
            seen_topic = True
        else:
            retained.add(pair)
    if label == 'P17' and not seen_topic:
        return None
    sql = 'SELECT 1 FROM claims WHERE subject=? AND object=? AND property=?'
    support = {p for p in pairs if db.execute(sql, (*p, int(label[1:]))).fetchone()}
    return category, len(entities), count, len(pairs), len(support), len(retained), len(retained & support)


def check_examples(source, db):
    """Check the interpretation of selected rows against the frozen inputs."""
    def body_rows(name, field):
        record = json.loads(source.read('json/' + name + '.json'))
        return record[field][len(record['header']):]

    def targets(item, prop):
        sql = 'SELECT object FROM claims WHERE subject=? AND property=?'
        return {'Q' + str(row[0]) for row in db.execute(sql, (int(item[1:]), prop))}

    club = body_rows('enwiki-10257-6', 'entity')
    if not (club[1][2] == club[7][2] == 'Q958369'
            and club[1][4] in targets(club[1][2], 115)
            and club[7][4] not in targets(club[7][2], 115)):
        raise ValueError('Mismatch in the match venue example')
    india = body_rows('enwiki-375986-1', 'entity')[2]
    if not (india[0] == 'Q1164' and india[4] in targets(india[0], 36)
            and india[5] not in targets(india[0], 36)):
        raise ValueError('Mismatch in the largest city example')
    rounds = 'enwiki-11632002-10'
    if ([row[1] for row in body_rows(rounds, 'text')] != [f'Round {i}' for i in range(1, 5)]
            or {row[1] for row in body_rows(rounds, 'entity')} != {'Q925056'}
            or any('#' in row[1] for row in body_rows(rounds, 'link'))):
        raise ValueError('Mismatch in the round example')


def extract(archive, db):
    report = json.loads((HERE / 'report.json').read_bytes())
    digest = sha256()
    with archive.open('rb') as stream:
        for chunk in iter(lambda: stream.read(2**20), b''):
            digest.update(chunk)
    if digest.hexdigest() != report['sha256']:
        raise ValueError('Wrong archive')
    with ZipFile(archive) as source:
        check_examples(source, db)
        targets = defaultdict(list)
        with source.open('gt/CTA_mammotab_gt.csv') as stream:
            for line in stream:
                if line.rstrip().endswith(b'/Q27020041'):
                    name, column, _ = line.decode('ascii').split(',')
                    targets[name].append((int(column), None, SEASON))
        with source.open('gt/CPA_mammotab_gt.csv') as stream:
            for line in stream:
                name, a, b, label = line.decode('ascii').strip().split(',')
                if label in VENUE or label in {'P17', 'P36', 'P27'}:
                    targets[name].append((int(a), int(b), label))
        expected = {}
        for task in ('cta', 'cpa'):
            with (HERE / (task + '.tsv')).open(encoding='ascii') as stream:
                for r in csv.DictReader(stream, delimiter='\t'):
                    if r['label'] in VENUE | {'P17', 'P36', 'P27', SEASON}:
                        expected[r['label']] = int(r['all'])
        if Counter(p for group in targets.values() for _, _, p in group) != expected:
            raise ValueError('Wrong task label totals')
        result = []
        for name in sorted(targets):
            table = json.loads(source.read('json/' + name + '.json'))
            if table['stats'].get('llm_attempts') or table['stats'].get('llm_links'):
                raise ValueError(f'Unexpected model activity in {name}')
            for a, b, label in targets[name]:
                metrics = measure(table, a, b, label, db)
                if metrics:
                    category, *counts = metrics
                    result.append((category, name, a, '' if b is None else b, label, *counts))
    return sorted(tuple(map(str, row)) for row in result)


def summarize(rows):
    groups = defaultdict(Counter)
    tables, pages = defaultdict(set), defaultdict(set)
    coords = set()
    for category, name, left, right, label, n, k, m, votes, after, after_votes in rows:
        key = name, left, right
        if key in coords:
            raise ValueError(f'Duplicate {key}')
        coords.add(key)
        n, k, m = map(int, (n, k, m))
        if not (n > 0 and 0 <= k <= n and 0 <= m <= n):
            raise ValueError(f'Bad evidence at {key}')
        for group in [category] + (['cpa_total'] if category.startswith('cpa_') else []):
            counts = groups[group]
            tables[group].add(name)
            pages[group].add(name.split('-')[1])
            counts['assignments'] += 1
            counts['full'] += k == n
            if label == SEASON:
                if category != 'cta_phase_season' or any((right, votes, after, after_votes)):
                    raise ValueError(f'Bad class fields at {key}')
                counts['threshold'] += k / n >= min(1.0, 0.6 + 0.4 / max(n - 2, 1))
                counts['full_single_item'] += k == n and m == 1
            else:
                v, r, u = map(int, (votes, after, after_votes))
                if not (2 <= m <= k and m // 2 < v <= m and 0 <= u <= min(v, r)
                        and 0 <= v - u <= m - r and left != right):
                    raise ValueError(f'Bad votes at {key}')
                counts['half'] += 2 * k >= n
                counts['half_five'] += 2 * k >= n and m >= 5
                counts['unanimous'] += v == m
                counts['full_unanimous'] += k == n and v == m
                counts['distinct_pair_sum'] += m
                counts['supporting_pair_sum'] += v
                if category == TOPIC:
                    counts['below_two_without_topic'] += r < 2
    for category, counts in groups.items():
        counts.update(tables=len(tables[category]), pages=len(pages[category]))
    return dict(groups)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--archive', type=Path)
    parser.add_argument('--index', type=Path)
    parser.add_argument('--export', type=Path)
    args = parser.parse_args()
    if bool(args.archive) != bool(args.index) or (args.export and not args.archive):
        parser.error('Full extraction requires --archive and --index')
    if args.archive:
        release = json.loads((HERE / 'release.json').read_bytes())
        digest = sha256()
        with args.index.open('rb') as stream:
            for block in iter(lambda: stream.read(8 << 20), b''):
                digest.update(block)
        if digest.hexdigest() != release['inputs']['index']['sha256']:
            raise ValueError('Wrong graph snapshot')
        uri = args.index.resolve().as_uri() + '?mode=ro&immutable=1'
        with closing(sqlite3.connect(uri, uri=True)) as db:
            rows = extract(args.archive, db)
    if args.export:
        summary = summarize(rows)
        args.export.mkdir(parents=True, exist_ok=True)
        with (args.export / 'residual.tsv').open('x', encoding='ascii', newline='') as stream:
            csv.writer(stream, delimiter='\t', lineterminator='\n', quoting=csv.QUOTE_ALL).writerows([FIELDS, *rows])
        with (args.export / 'residual.json').open('x', encoding='ascii') as stream:
            stream.write(json.dumps(summary, indent=2, sort_keys=True) + '\n')
    else:
        with (HERE / 'residual.tsv').open(encoding='ascii') as stream:
            reader = csv.reader(stream, delimiter='\t')
            if tuple(next(reader)) != FIELDS:
                raise ValueError('Bad TSV header')
            stored = list(map(tuple, reader))
        if args.archive and rows != stored:
            raise ValueError('Re-extracted evidence differs from residual.tsv')
        summary = summarize(stored)
        if summary != json.loads((HERE / 'residual.json').read_bytes()):
            raise ValueError('Summary differs from residual.json')
    print(json.dumps(summary, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
