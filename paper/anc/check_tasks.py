"""Independently verify the English task files in a MammoTab ZIP or export directory."""

import argparse
from collections import Counter
from contextlib import nullcontext
import csv
from hashlib import sha256
import json
from pathlib import Path
import re
from zipfile import ZipFile


def lines(stream, checksum):
    for line in stream:
        checksum.update(line)
        yield line.rstrip(b"\r\n")


def check(source, task, report, reviewed=None):
    names = [f"{folder}/{task}_mammotab_{folder}.csv" for folder in ("gt", "target")]
    hashes = [sha256(), sha256()]
    labels = {"CEA": "items", "CTA": "classes", "CPA": "properties"}
    pattern = re.compile(rb"enwiki-[0-9]+-[0-9]+")
    coordinate = re.compile(rb"[0-9]+" if task == "CTA" else rb"[0-9]+,[0-9]+")
    identifier = re.compile(rb"P([0-9]+)" if task == "CPA" else rb"http://www\.wikidata\.org/entity/Q([0-9]+)")
    current, tables, seen, distinct = None, set(), set(), set()
    counts = Counter()
    remaining = dict(reviewed or {})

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
            if remaining and key in remaining and label != remaining.pop(key):
                raise ValueError(f"{task} row {i} disagrees with the reviewed assignment")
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
    if remaining:
        raise ValueError(f"Missing reviewed coordinates in {task}")
    for name, checksum in zip(names, hashes):
        if checksum.hexdigest() != report["output_sha256"][name]:
            raise ValueError(f"Digest mismatch for {name}")
    c = report["counts"]
    if task == "CEA" and (counts["nil"] != c["nil"] or counts["unknown"] != c["unknown_linked"] + c["unknown_unlinked"]):
        raise ValueError("CEA label totals disagree with the replay")
    if (len(distinct) != report["distinct_" + labels[task]] or counts.total() != c[task]
            or len(tables) != c["tables_with_cpa" if task == "CPA" else "tables"]):
        raise ValueError(f"Disagreement with the replay totals for {task}")
    print(task, counts.total(), "matching targets,", len(distinct), "distinct identifiers,", dict(counts))


def reviewed_cells(folder, report, release):
    """The two review files cover disjoint subsets of the rule assignments."""
    reviewed = {}
    for filename, field in (("review.tsv", "assigned"), ("veto.tsv", "proposal")):
        with (folder / filename).open(encoding="utf-8", newline="") as stream:
            for row in csv.DictReader(stream, delimiter="\t"):
                key = f"{row['table']},{row['row']},{row['column']}".encode("ascii")
                if key in reviewed or not re.fullmatch(r"Q[1-9][0-9]*", row[field]):
                    raise ValueError(f"{filename} contains a duplicate coordinate or invalid item")
                reviewed[key] = ("http://www.wikidata.org/entity/" + row[field]).encode("ascii")
    statuses = report["assigned_item_statuses"]
    rule = release["column_evidence_experiment"]
    if (len(reviewed) != statuses["column_evidence"] or len(reviewed) != rule["links"]
            or rule["inferences"] or release["llm_model"] is not None or statuses.get("llm")
            or rule["policy"] != release["column_evidence_policy"] or release["sha256"] != report["sha256"]):
        raise ValueError("Reviewed assignments or release do not match the replay")
    return reviewed


def check_manifest(source, report, release):
    """Bind the final archive, task hashes and correction record to this supplement."""
    manifest = json.loads(source.read("manifest.json"))
    for key in ("quality", "column_evidence_experiment", "cea_equivalences", "llm_model", "column_evidence_policy"):
        if manifest[key] != release[key]:
            raise ValueError(f"Release manifest differs at {key}")
    if manifest["refinement"] != report["final_refinement"]:
        raise ValueError("The final correction record differs")
    for task in ("CEA", "CTA", "CPA"):
        for folder in ("gt", "target"):
            path = f"{folder}/{task}_mammotab_{folder}.csv"
            expected = {"rows": report["counts"][task], "sha256": report["output_sha256"][path]}
            if manifest["tasks"][f"{task}_{folder}"] != expected:
                raise ValueError(f"Manifest disagrees with the replay at {path}")


def check_rule_status(source, reviewed):
    """Require the archived status and item at every reviewed body coordinate."""
    for key, iri in reviewed.items():
        name, row, column = key.decode("ascii").split(",")
        table = json.loads(source.read(f"json/{name}.json"))
        i, j = int(row) + len(table["header"]), int(column)
        if (table["link_status"][i][j] != "column_evidence"
                or table["entity"][i][j] != iri.rsplit(b"/", 1)[1].decode("ascii")):
            raise ValueError(f"Rule assignment differs at {key!r}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    args = parser.parse_args()
    here = Path(__file__).resolve().parent
    report = json.loads((here / "report.json").read_bytes())
    release = json.loads((here / "release.json").read_bytes())
    reviewed = reviewed_cells(here, report, release)
    if not args.source.is_dir():
        digest = sha256()
        with args.source.open("rb") as stream:
            for block in iter(lambda: stream.read(8 << 20), b""):
                digest.update(block)
        if digest.hexdigest() != report["sha256"]:
            raise ValueError("Different source ZIP")
    with nullcontext(args.source) if args.source.is_dir() else ZipFile(args.source) as source:
        if isinstance(source, ZipFile):
            check_manifest(source, report, release)
            check_rule_status(source, reviewed)
        for task in ("CPA", "CTA", "CEA"):
            check(source, task, report, reviewed if task == "CEA" else None)
    print(len(reviewed), "rule-based assignments reconciled")
