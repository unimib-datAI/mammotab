"""Recompute the masked-link diagnostics on the corrected archive.

Put the frozen work/regole-corrette/app and work/regole-corrette directories
on PYTHONPATH. Read generazione.json and modifiche.jsonl from the same
generation. The sensitivity split retains the original contextual ledger's
page set, while both rounds of abstentions constrain candidate transfers.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

from mammotab_replay import digest, ordered_results
from mammotab_verify import HEADINGS, PARTS, decisions, title_rows
from zipreader import ENTRY, MANIFEST, STATS, directory, mapped, member


def check_transfers(name, table, reviewed, counts, strata):
    # Re-evaluate the transfer rule on final headings, links and items.
    # Preserve unlinked abstentions from both rounds of identity review.
    h = len(table['header'])
    state, entities, types = table['link_status'], table['entity'], table['types']
    for i, j in reviewed:
        if state[i+h][j] == 'unlinked':
            state[i+h][j] = 'withheld'
    copies = {}
    if table['stats'].get('column_repeats'):
        for i in range(h, len(state)):
            for j, status in enumerate(state[i]):
                if status == 'column_repeat':
                    copies[i-h, j] = entities[i][j], types[i][j]
                    state[i][j], entities[i][j], types[i][j] = 'unlinked', '', []
    donors = decisions(table, counts, strata)
    expected = {(i, j): (entities[h+r][j], types[h+r][j]) for (i, j), r in donors.items()}
    if expected != copies or len(copies) != table['stats'].get('column_repeats', 0):
        raise ValueError(f'Transfers not reproducible in {name}')
    counts['tables'] += 1
    counts['tables_with_fills'] += bool(copies)


def review_plan(manifest, changes):
    reviewed = {k: list(v['coordinates']) for k, v in manifest['contextual_review']['tables'].items()
                if v['reason'] == 'applied'}
    pages = {int(k.split('-')[1]) for k in reviewed}
    corrections = manifest['refinement']
    raw = changes.read_bytes()
    if sha256(raw).hexdigest() != corrections['changes_sha256']:
        raise ValueError('Different correction ledger')
    total = 0
    for line in raw.splitlines():
        edit = json.loads(line)
        total += len(edit['changes'])
        if edit['changes'] and not edit['excluded']:
            reviewed.setdefault(edit['table'], []).extend(
                (i, j) for i, j, _, _ in edit['changes'])
    if total != corrections['counts']['changes']:
        raise ValueError('Correction count differs from the manifest')
    return reviewed, pages


def batches(archive, data, reviewed, pages):
    batch = []
    for key, pair in directory(archive, data, {}):
        name = key.decode('ascii')
        page = int(name.split('-')[1])
        split = 'development' if page % 5 else 'validation'
        if split == 'validation' and page in pages:
            split = 'validation_reviewed_pages'
        entry = ENTRY.unpack_from(pair, ENTRY.size)
        batch.append((name, entry, reviewed.get(name, ()), split))
        if len(batch) == 2500:
            yield archive, batch
            batch = []
    if batch:
        yield archive, batch


def process_batch(job):
    archive, batch = job
    counts, strata = ({k: Counter() for k in PARTS} for _ in range(2))
    with mapped(archive) as data:
        for name, entry, reviewed, split in batch:
            check_transfers(name, json.loads(member(data, entry)), reviewed, counts[split], strata[split])
    return counts, strata


def verify(archive, generation, changes, workers=1):
    if workers < 1:
        raise ValueError('Workers must be positive')
    with archive.open('rb') as stream:
        if digest(stream) != generation['sha256']:
            raise ValueError('Different source ZIP')
    counts, strata = ({k: Counter() for k in PARTS} for _ in range(2))
    with mapped(archive) as data:
        meta = {}
        total = sum(1 for _ in directory(archive, data, meta))
        manifest = json.loads(member(data, meta[MANIFEST]))
        stats = json.loads(member(data, meta[STATS]))
        if (total != generation['totals']['tables'] or stats != generation['statistics']
                or manifest['refinement']['sha256'] != generation['base_sha256']
                or manifest['refinement']['counts'] != generation['changes']):
            raise ValueError('Different generation metadata')
        reviewed, pages = review_plan(manifest, changes)
        inputs = batches(archive, data, reviewed, pages)
        for part_counts, part_strata in ordered_results(process_batch, inputs, workers):
            for split in PARTS:
                counts[split].update(part_counts[split])
                strata[split].update(part_strata[split])
    if (sum(part['tables'] for part in counts.values()) != total or
            sum(part['selected_fills'] for part in counts.values()) != stats['column_repeats']):
        raise ValueError('Inconsistent table or transfer totals')
    for groups in (counts, strata):
        groups['validation_without_reviewed_pages'] = groups['validation'].copy()
        groups['validation'].update(groups['validation_reviewed_pages'])
    masks = [dict(zip(HEADINGS['maschere'].split(), row, strict=True)) for row in title_rows(strata)]
    # Only the historical intervention counts come from the checkpoint.
    # Replace all mask counters, including events that fell to zero.
    reference = manifest['checkpoint_refinement']
    for split in ('development', 'validation'):
        part = reference[split]
        for key in list(part):
            if key in {'tables', 'tables_with_fills', 'direct', 'repeated'} or key.endswith(('_match', '_miss', '_fills')):
                del part[key]
        part.update(counts[split])
    measurements = {k: reference.get(k, v) for k, v in counts.items()}
    return dict(sha256=generation['sha256'], refinement=reference, masks=masks,
                measurements=measurements, checked_counts=counts,
                review=dict(pages=len(pages), validation_pages=sum(p % 5 == 0 for p in pages)))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('archive', type=Path)
    parser.add_argument('generation', type=Path, help='Release generazione.json')
    parser.add_argument('output', type=Path)
    parser.add_argument('--changes', type=Path, help='Defaults to modifiche.jsonl beside generazione.json')
    parser.add_argument('--workers', type=int, default=1)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output already exists')
    path = args.changes or args.generation.with_name('modifiche.jsonl')
    result = verify(args.archive, json.loads(args.generation.read_bytes()), path, args.workers)
    with args.output.open('x') as out:
        print(json.dumps(result, indent=2, sort_keys=True), file=out)
