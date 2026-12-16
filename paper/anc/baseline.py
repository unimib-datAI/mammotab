"""Reconstruct the no-proposal and veto task streams with final corrections fixed.

No model calls are made here. context_changes.tsv records the results of
replaying the annotator. proposals.json records the effects of the actual
veto decisions, including the dependent column type.
"""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
MODES = ("none", "veto")


def label(value):
    return ("http://www.wikidata.org/entity/" + value if value.startswith("Q") else value).encode("ascii")


def edits():
    changes = {f"{side}/{task}_mammotab_{side}.csv": {m: {} for m in MODES}
               for task in ("CEA", "CTA", "CPA") for side in ("gt", "target")}

    def add(mode, task, fields, before, after):
        key = ",".join(str(k) for k in fields if k != "").encode("ascii")
        gt = key + b"," + label(before)
        dest = changes[f"gt/{task}_mammotab_gt.csv"][mode]
        if before == "-" or gt in dest or after not in ("UNKNOWN", "-"):
            raise ValueError(f"Unexpected or duplicate coordinate {key}")
        dest[gt] = b"" if after == "-" else key + b"," + label(after)
        if after == "-":
            changes[f"target/{task}_mammotab_target.csv"][mode][key] = b""

    with (HERE / "context_changes.tsv").open(encoding="ascii", newline="") as src:
        for record in csv.DictReader(src, delimiter="\t"):
            if record["mode"] == "none":
                add("none", record["task"], (record["table"], record["first"], record["column"]),
                    record["reference"], record["variant"])
    trace = json.loads((HERE / "proposals.json").read_bytes())
    for name, task, *idx, old, new in trace["changes_from_gguf"]:
        add("veto", task, [name, *idx], new, old)
    return changes


def project(open_chunks):
    result = {}
    for name, changes in edits().items():
        reference = sha256()
        controls = {m: sha256() for m in MODES}
        carry = b""
        count = 0
        # A QID disappears only if every one of its occurrences is removed.
        track = name == "gt/CEA_mammotab_gt.csv"
        removed = {m: Counter(k.rpartition(b",")[2] for k in d if b"/Q" in k)
                   for m, d in changes.items()}
        selected = set().union(*(c.keys() for c in removed.values()))
        seen = Counter()
        description = {m: dict(changed=len(d), dropped=sum(not x for x in d.values()))
                       for m, d in changes.items()}
        for chunk in open_chunks(name):
            reference.update(chunk)
            rows = (carry + chunk).split(b"\r\n")
            carry = rows.pop()
            count += len(rows)
            if not rows:
                continue
            if track:
                for row in rows:
                    q = row.rpartition(b",")[2]
                    if q in selected:
                        seen[q] += 1
            raw = b"\r\n".join(rows) + b"\r\n"
            for mode, d in changes.items():
                if not d:
                    controls[mode].update(raw)
                    continue
                actual = [d.pop(row, row) for row in rows]
                if description[mode]["dropped"]:
                    actual = [row for row in actual if row]
                if actual:
                    controls[mode].update(b"\r\n".join(actual) + b"\r\n")
        if carry or any(changes.values()):
            raise ValueError(f"Unmatched rows or incomplete data in {name}")
        for m in MODES:
            description[m].update(sha256=controls[m].hexdigest(), rows=count-description[m]["dropped"])
            if track:
                if removed[m] - seen:
                    raise ValueError("Missing item assignments")
                description[m]["items_removed"] = removed[m].total()
                description[m]["unique_items_lost"] = sum(seen[q] == n for q, n in removed[m].items())
        result[name] = dict(rows=count, sha256=reference.hexdigest(), **description)
    return result


def check(open_chunks):
    release = json.loads((HERE / "release.json").read_bytes())
    actual = project(open_chunks)
    if actual != release["projections"]:
        raise ValueError("Corrected comparison differs from recorded task streams")
    for name, record in actual.items():
        print(name, *(f"{m} {record[m]['sha256']}" for m in MODES))


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("archive", type=Path)
    args = cli.parse_args()
    with ZipFile(args.archive) as source:
        def blocks(name):
            with source.open(name) as stream:
                yield from iter(lambda: stream.read(1 << 20), b"")
        check(blocks)
