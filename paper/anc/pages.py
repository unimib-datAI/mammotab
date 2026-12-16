"""Recount distinct source pages per label from the two archived ground-truth streams."""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
import csv
import json
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent


def count(source, task, report):
    name = f"gt/{task.upper()}_mammotab_gt.csv"
    digest, totals, pages = sha256(), Counter(), defaultdict(set)
    with source.open(name) as stream:
        for record in stream:
            digest.update(record)
            head, raw = record.rstrip(b"\r\n").rsplit(b",", 1)
            if task == "cta" and raw == b"UNKNOWN":
                continue
            label = raw.split(b"/")[-1].decode("ascii")
            totals[label] += 1
            pages[label].add(int(head.split(b"-", 2)[1]))
    with (HERE / f"{task}.tsv").open(encoding="ascii") as f:
        expected = {r["label"]: int(r["all"]) for r in csv.DictReader(f, delimiter="\t")}
    if digest.hexdigest() != report["output_sha256"][name] or totals != expected:
        raise ValueError(f"{task} counts or input do not match the release")
    return {label: len(ids) for label, ids in pages.items()}


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("--output", type=Path)
    args = p.parse_args()
    report = json.loads((HERE / "report.json").read_bytes())
    digest = sha256()
    with args.archive.open("rb") as stream:
        for chunk in iter(lambda: stream.read(8 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != report["sha256"]:
        raise ValueError("Different source ZIP")
    with ZipFile(args.archive) as source:
        counts = {k: count(source, k, report) for k in ("cta", "cpa")}
    if args.output:
        args.output.write_text(json.dumps(counts, sort_keys=True, indent=1) + "\n", encoding="ascii")
    elif counts != json.loads((HERE / "pages.json").read_bytes()):
        raise ValueError("Page counts differ")
    print("Distinct page counts reconciled for", sum(map(len, counts.values())), "labels")
