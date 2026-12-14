"""Time SemTab export with stored CPA assignments. Run from the repository root.

    git show 7fb91db:utilities/semtab.py > work/baseline.py
    python -m paper.benchmark_export work/mammotab_dataset_en_2026-11-01-audited.zip --baseline work/baseline.py

Omit --baseline for the current exporter alone. Loading the sample and CPA file
and verifying the decompressed output are outside the timed interval.
On inputs with column repeats, the two historical variants also aggregate that
counter. No output file is rewritten or excluded from the comparison.
"""

import argparse
import csv
import gzip
from hashlib import sha256
from io import TextIOWrapper
import json
from pathlib import Path
import random
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter
from types import ModuleType
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from utilities import semtab
from utilities.augmentations import TableAugmenter


BASELINE_SHA256 = "902fba3cd792648efe19b3dc9db75ced4587aed5560a9d931bf5c8221f550f42"


def variants(baseline, *, column_repeats=False):
    if baseline:
        source = baseline.read_bytes()
        if sha256(source).hexdigest() != BASELINE_SHA256:
            raise ValueError("Expected the exact utilities/semtab.py from 7fb91db")
        # Compile only the verified bytes, never a sibling module or cached bytecode.
        buffered = source.replace(b"json.dump(table, stream, ensure_ascii=False)",
                                  b"stream.write(json.dumps(table, ensure_ascii=False))")
        for name, code in (("baseline", source), ("buffered", buffered)):
            module = ModuleType(name)
            exec(compile(code, name, "exec"), vars(module))
            if column_repeats:
                # The current summary omits this field entirely when the count is zero.
                pos = module.METRICS.index("entities_inferred") + 1
                module.METRICS = module.METRICS[:pos] + ("column_repeats",) + module.METRICS[pos:]
            yield module
    yield semtab


def sample(path):
    with ZipFile(path) as archive:
        members = (m for m in archive.infolist() if m.filename.startswith("json/") and m.filename.endswith(".json"))
        tables = {Path(m.filename).stem: json.loads(archive.read(m))
                  for number, m in enumerate(members) if number % 1000 == 0}
        if not tables:
            raise ValueError("No table JSON records")
        properties = {id(table): {} for table in tables.values()}
        with TextIOWrapper(archive.open("gt/CPA_mammotab_gt.csv"), encoding="utf-8", newline="") as stream:
            for name, left, right, prop in csv.reader(stream):
                if name in tables:
                    properties[id(tables[name])][int(left), int(right)] = prop
    return list(tables.items()), properties


class StoredPredicates:
    def __init__(self, properties):
        self.properties = properties

    def annotate_table(self, table, *, wiki=None):
        return self.properties[id(table)]


def products(root):
    """Yield the unmodified payload bytes, independent of container timestamps."""
    with ZipFile(root / "out.zip") as archive:
        for member in archive.infolist():
            yield member.filename, archive.read(member)
    for folder in ("gt", "target"):
        for task in ("CEA", "CPA", "CTA"):
            name = f"{folder}/{task}_mammotab_{folder}.csv"
            with gzip.open(root / (name + ".gz")) as stream:
                yield name, stream.read()
    yield "mammostats_semtab.json", (root / "mammostats_semtab.json").read_bytes()


def verify(payloads, reference):
    """Retain the first run for direct byte comparisons and keep the original digest."""
    digest = sha256()
    first = not reference
    count = 0
    for name, data in payloads:
        if first:
            reference.append((name, data))
        elif count >= len(reference) or reference[count] != (name, data):
            raise ValueError(f"Different export member or contents at {name}")
        digest.update(data)
        count += 1
    if count != len(reference):
        raise ValueError(f"Missing export member {reference[count][0]}")
    return digest.hexdigest()


def run(module, tables, properties, reference):
    with TemporaryDirectory(dir="work") as tmp, patch.object(module, "PredicateAnnotator", StoredPredicates):
        root = Path(tmp)
        augmenter = TableAugmenter({}, random.Random(0), None, "en")
        start = perf_counter()
        with ZipFile(root / "out.zip", "x", ZIP_DEFLATED, compresslevel=1) as archive:
            module.export_dataset(tables, root, root / "stats.sqlite", properties, augmenter, archive=archive)
        elapsed = perf_counter() - start

        return elapsed, verify(products(root), reference)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archive", type=Path)
    parser.add_argument("--baseline", type=Path, help="Pinned 7fb91db exporter for both comparison variants")
    parser.add_argument("--iterations", type=int, default=6, help="Measured rounds after one warm-up")
    args = parser.parse_args()
    if args.iterations < 1:
        parser.error("--iterations must be positive")
    tables, properties = sample(args.archive)
    repeats = sum(t["stats"].get("column_repeats", 0) for _, t in tables)
    order = list(variants(args.baseline, column_repeats=bool(repeats)))
    if args.baseline and repeats:
        print("historical_metric_added column_repeats", repeats)
    print("tables", len(tables), "cells", sum(t["stats"]["tot_cells"] for _, t in tables))
    Path("work").mkdir(exist_ok=True)
    times = {module.__name__: [] for module in order}
    reference = []
    for iteration in range(args.iterations + 1):
        for module in order:
            elapsed, digest = run(module, tables, properties, reference)
            print(iteration, module.__name__, elapsed, digest, flush=True)
            if iteration:
                times[module.__name__].append(elapsed)
        order = order[1:] + order[:1]
    print("median_seconds", json.dumps({name: median(values) for name, values in times.items()}))
    print("verified_files", len(reference), "payload_bytes", sum(len(data) for _, data in reference))


if __name__ == "__main__":
    main()
