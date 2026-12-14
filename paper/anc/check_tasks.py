"""Independently verify the English task files in a MammoTab ZIP or export directory."""

import argparse
from collections import Counter
from contextlib import nullcontext
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile


def lines(stream, checksum):
    for line in stream:
        checksum.update(line)
        yield line.rstrip(b"\r\n")


def check(source, task, report):
    names = [f"{folder}/{task}_mammotab_{folder}.csv" for folder in ("gt", "target")]
    hashes = [sha256(), sha256()]
    labels = {"CEA": "items", "CTA": "classes", "CPA": "properties"}
    pattern = re.compile(rb"enwiki-[0-9]+-[0-9]+")
    coordinate = re.compile(rb"[0-9]+" if task == "CTA" else rb"[0-9]+,[0-9]+")
    identifier = re.compile(rb"P([0-9]+)" if task == "CPA" else rb"http://www\.wikidata\.org/entity/Q([0-9]+)")
    current, tables, seen, distinct = None, set(), set(), set()
    counts = Counter()

    def open_member(name):
        return source.open(name) if isinstance(source, ZipFile) else (source / name).open("rb")

    with open_member(names[0]) as gt, open_member(names[1]) as target:
        for i, (entry, key) in enumerate(zip(lines(gt, hashes[0]), lines(target, hashes[1]), strict=True), 1):
            position, _, label = entry.rpartition(b",")
            table, _, coords = key.partition(b",")
            if position != key or not coordinate.fullmatch(coords):
                raise ValueError(f"{task} row {i} does not match the target")
            if current != table:
                if not pattern.fullmatch(table) or table in tables:
                    raise ValueError(f"{task} row {i} has an invalid or noncontiguous table ID")
                tables.add(table)
                seen.clear()
                current = table
            if coords in seen:
                raise ValueError(f"{task} row {i} repeats a target")
            seen.add(coords)
            if task == "CPA" and len(set(coords.split(b","))) < 2:
                raise ValueError(f"{task} row {i} links a column to itself")
            if label == b"NIL" and task == "CEA":
                counts["nil"] += 1
            elif label == b"UNKNOWN" and task != "CPA":
                counts["unknown"] += 1
            elif match := identifier.fullmatch(label):
                distinct.add(int(match[1]))
                counts["assigned"] += 1
            else:
                raise ValueError(f"{task} row {i} has an invalid label")
    for name, checksum in zip(names, hashes):
        if checksum.hexdigest() != report["output_sha256"][name]:
            raise ValueError(f"Digest mismatch for {name}")
    c = report["counts"]
    if (len(distinct) != report["distinct_" + labels[task]] or counts.total() != c[task]
            or len(tables) != c["tables_with_cpa" if task == "CPA" else "tables"]):
        raise ValueError(f"Disagreement with the replay totals for {task}")
    print(task, counts.total(), "matching targets,", len(distinct), "distinct identifiers,", dict(counts))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    report = json.loads(Path(__file__).with_name("report.json").read_text())
    with nullcontext(args.source) if args.source.is_dir() else ZipFile(args.source) as source:
        for task in ("CPA", "CTA", "CEA"):
            check(source, task, report)
