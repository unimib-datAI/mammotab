"""Recompute the evidence files from the corrected archive and verify all six task streams.

From the project root, with the frozen correction kit and its completed audit:

    D=work/regole-corrette
    export PYTHONPATH="$PWD/$D/app:$PWD/$D"
    S="$D/results"
    Z="$S/mammotab_dataset_en_2026-11-01-quality-rules-corrected.zip"
    W=work/fresh-analysis
    mkdir "$W"
    python3 -P paper/prepare_replay.py "$Z" "$S/generazione.json" "$W/replay" --workers 5
    python3 -P paper/prepare_masks.py "$Z" "$S/generazione.json" "$W/verification.json"
    python3 -P "$D/app/mammotab_siblings.py" "$Z" "$W/siblings.json"
    python3 -P paper/anc/analysis.py --replay "$W/replay" --siblings "$W/siblings.json" --verification "$W/verification.json" --audit "$D/qa" --output paper/results.tex

The kit's audit.py generates audit.json, audit.csv.gz and conflitti.json in
qa/. The kit also includes the verified list of identity vetoes, astensioni.json.
The -P option in Python 3.12 prevents the live checkout from shadowing the
snapshot. The last command checks the per-label page counts in the supplement
and refreshes the other core aggregate files. The raw replay report retains
checkpoint metadata until that command attaches the new masking measurements.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import ExitStack
from functools import lru_cache
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from mammotab_audit import HEADERS
from mammotab_replay import TASK_FILES, ordered_results, process_batch
from utilities.semtab import annotation_rows
from zipreader import ENTRY, MANIFEST, STATS, directory, mapped, member, task_digest, task_name


def properties(data, metadata, *, only=None):
    rows = defaultdict(dict)
    for line in member(data, metadata[task_name("CPA", "gt")]).splitlines():
        name, left, right, value = line.split(b",")
        if only is not None and name not in only:
            continue
        key = int(left), int(right)
        if key[0] == key[1] or min(key) < 0 or key in rows[name]:
            raise ValueError(f"Bad CPA direction in {name!r}")
        rows[name][key] = value.decode("ascii")
    return rows


def batches(archive, data, assignments):
    batch, size = [], 0
    for name, pair in directory(archive, data, {}):
        batch.append((name.decode("ascii"), pair, assignments.pop(name, {})))
        size += ENTRY.unpack_from(pair, ENTRY.size)[2]
        if len(batch) >= 440 or size >= 5_000_000:
            yield archive, batch
            batch, size = [], 0
    if batch:
        yield archive, batch
    if assignments:
        raise ValueError("Missing table for CPA assignment")


@lru_cache(maxsize=1)
def worker_view(archive):
    return mapped(archive)


def evaluate(inputs):
    archive, batch = inputs
    data = worker_view(archive)
    records, hashes = [], []
    for name, pair, props in batch:
        body = member(data, ENTRY.unpack_from(pair))
        raw = member(data, ENTRY.unpack_from(pair, ENTRY.size))
        records.append((name, raw, body, props))
        hashes.append((name, sha256(body).digest()))
    return process_batch(records), hashes


def duplicate_report(archive, data, metadata, groups, checksum):
    """Compare exact sorted task coordinates and labels, ignoring local table IDs."""
    needed = {name.encode("ascii"): key for key, group in groups.items() for name in group}
    props = properties(data, metadata, only=needed)
    signatures = defaultdict(set)
    for name, pair in directory(archive, data, {}):
        key = needed.pop(name, None)
        if key is None:
            continue
        table = json.loads(member(data, ENTRY.unpack_from(pair, ENTRY.size)))
        records = annotation_rows(name.decode("ascii"), table, props.pop(name, {}))
        labels = sorted((task, row[1:]) for task, row in records)
        signatures[key].add(sha256(repr(labels).encode("utf-8")).digest())
    if needed or props:
        raise ValueError("Incomplete duplicate comparison")
    return dict(sha256=checksum, groups=list(groups.values()),
                variants=sum(len(variants) > 1 for variants in signatures.values()))


def collect(archive, reference, output, workers):
    with mapped(archive) as data, ExitStack() as stack:
        checksum = sha256(data).hexdigest()
        if checksum != reference["sha256"] or archive.name != reference["archive"]:
            raise ValueError("Different source ZIP")
        metadata = {}
        total = sum(1 for _ in directory(archive, data, metadata))
        manifest = json.loads(member(data, metadata[MANIFEST]))
        statistics = json.loads(member(data, metadata[STATS]))
        if (total != reference["totals"]["tables"] or statistics != reference["statistics"]
                or manifest["tasks"] != reference["tasks"]
                or manifest["refinement"]["sha256"] != reference["base_sha256"]
                or manifest["refinement"]["counts"] != reference["changes"]):
            raise ValueError("Different generation metadata")
        counts, states, classes, predicates = Counter(), Counter(), Counter(), Counter()
        items = set()
        signatures = {k: sha256() for k in TASK_FILES}
        streams = {k: stack.enter_context((output / k).open("xb")) for k in HEADERS}
        for key, header in HEADERS.items():
            streams[key].write(header)
        first, groups = {}, defaultdict(list)
        limit = 100_000
        inputs = batches(archive, data, properties(data, metadata))
        for result, hashes in ordered_results(evaluate, inputs, workers):
            chunks, n, s, c, p, q = result
            for key, chunk in chunks.items():
                if key in streams:
                    streams[key].write(chunk)
                else:
                    signatures[key].update(chunk)
            for name, key in hashes:
                if key in first:
                    if not groups[key]:
                        groups[key].append(first[key])
                    groups[key].append(name)
                else:
                    first[key] = name
            counts.update(n)
            states.update(s)
            classes.update(c)
            predicates.update(p)
            items.update(q)
            if counts["tables"] >= limit:
                print(counts["tables"], "tables", flush=True)
                limit += 100_000
        del first
        checksums = {}
        for (task, kind), path in TASK_FILES.items():
            actual, rows = task_digest(data, metadata[path.encode("ascii")])
            expected = reference["tasks"][task + "_" + kind]
            if (actual != signatures[task, kind].hexdigest() or rows != counts[task]
                    or expected != dict(sha256=actual, rows=rows)):
                raise ValueError(f"Task stream mismatch for {path}")
            checksums[path] = actual
        duplicates = duplicate_report(archive, data, metadata, groups, checksum)
    if (len(items) != statistics["all_entities"]
            or classes.total() != statistics["found_perfect_types"]
            or states["column_evidence"] != statistics["column_evidence_links"]
            or states["llm"] or statistics["llm_links"] or statistics["llm_attempts"]
            or any(counts[k] != statistics[v] for k, v in (
                ("tables", "n_tables"), ("cells", "cells"), ("rows", "rows"), ("columns", "cols"),
                ("item_linked", "entities_found"), ("item_unlinked", "entities_inferred"), ("nil", "nils")))
            or counts["CPA"] != reference["totals"]["relations_checked"]):
        raise ValueError("Replay disagrees with generation")
    for path in HEADERS:
        with (output / path).open("rb") as stream:
            digest = sha256()
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                digest.update(chunk)
            checksums[path] = digest.hexdigest()
    report = dict(counts=counts, assigned_item_statuses=states, distinct_items=len(items),
                  source=archive.name, generator=manifest["version"], wiki=manifest["wiki"],
                  wikidata_snapshot=manifest["wikidata_snapshot"], shards=len(manifest["wikipedia_dumps"]),
                  output_sha256=checksums, sha256=checksum, bytes=archive.stat().st_size,
                  final_refinement=manifest["refinement"], refinement=manifest["checkpoint_refinement"],
                  scope="CEA/CTA from stored assignments, CPA from stored properties, eligibility recomputed")
    for name, plural, counter in (("class", "classes", classes), ("property", "properties", predicates)):
        report["distinct_" + plural] = len(counter)
        report["top_" + plural] = [list(pair) for pair in counter.most_common(10)]
        report[name + "_singletons"] = sum(n == 1 for n in counter.values())
    (output / "report.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    (output / "duplicates.json").write_text(json.dumps(duplicates) + "\n")


def replay(archive, reference, output, workers):
    if output.exists():
        raise FileExistsError(output)
    with TemporaryDirectory(dir=output.parent) as temp:
        staging = Path(temp) / "replay"
        staging.mkdir()
        collect(archive, reference, staging, workers)
        staging.rename(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("reference", type=Path, help="Corrected release generazione.json")
    parser.add_argument("output", type=Path)
    parser.add_argument("--workers", type=int, default=1)
    args = parser.parse_args()
    if args.workers < 1:
        parser.error("workers must be positive")
    replay(args.archive, json.loads(args.reference.read_bytes()), args.output, args.workers)
