"""Reconcile the post hoc AI review and regenerate semantic.tex offline."""
import argparse
from collections import Counter
import csv
from hashlib import sha256
import json
from pathlib import Path
import re


HERE = Path(__file__).resolve().parent
TASKS = "RDTP"


def require(condition, label):
    if not condition:
        raise ValueError(f"Semantic audit mismatch: {label}")


def rows(name):
    with (HERE / f"{name}.tsv").open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def page(r):
    match = re.fullmatch(r"enwiki-([1-9]\d*)-[1-9]\d*", r["table"])
    require(match, "table ID")
    return int(match[1])


def coordinate(r):
    return r["table"], r["row"], r["column"]


def read_review(meta, name, left, right="column"):
    base = "semantic_" + name
    filename = base + ".tsv"
    digest = sha256((HERE / filename).read_bytes()).hexdigest()
    require(digest == meta["tsv_sha256"][filename], filename)
    data = rows(base)
    keys = {(r["table"], r[left], r[right]) for r in data}
    require(len(keys) == len(data), f"duplicate coordinate in {name}")
    for r in data:
        if "first" in r:
            require(0 < int(r["first"]) <= int(r["last"]), "source lines")
        if "revision" in r:
            require(int(r["revision"]) > 0, "source revision")
    return data


def sample(meta, excluded, values):
    data = read_review(meta, "sample", "index")
    frame = meta["frame"]
    taken = excluded.copy()
    for task in TASKS:
        group = [r for r in data if r["id"][0] == task]
        pages = {page(r) for r in group}
        require(not pages & taken, "page exclusion or cross-group overlap")
        taken.update(pages)
        if task == "R":
            require(len(pages) == frame["transfer_pages"], "transfer pages")
            values["transfer_pages"] = len(pages)
            values["donors"] = sum(bool(r["donor"]) for r in group)
            values["source_matches"] = sum(int(r["source_match"]) for r in group)
            values["transfer_agreement"] = sum(r["read_A"] == r["read_B"] == r["released"] for r in group)
        else:
            require(len(pages) == len(group), "repeated page")
        ranks = []
        for number, r in enumerate(group, 1):
            require(r["id"] == f"{task}{number:03d}", "case order")
            index, col = int(r["index"]), int(r["column"])
            require(col >= 0 and (index == -1 if task == "T" else index >= 0), "coordinate")
            if task == "P":
                require(index != col, "property direction")
            key = {"R": "transfer", "P": "P"}.get(task, "table")
            parts = [meta["seed"], key, r["table"]]
            if task in "RP":
                parts.extend([r["index"], r["column"]])
            ranks.append(sha256("|".join(parts).encode("ascii")).digest()[:16])
            pattern = r"P[1-9]\d*" if task == "P" else r"Q[1-9]\d*"
            for field in ("released", "read_A", "read_B"):
                if r[field]:
                    require(re.fullmatch(pattern, r[field]), field)
            require(bool(r["released"]) == (r["verdict"] != "unassessed"), "assessed case")
            if task in "TP":
                require(0 < int(r["support"]) <= int(r["base"]), "support")
                if task == "P":
                    require(2 * int(r["support"]) > int(r["base"]), "sample property vote")
        require(ranks == sorted(ranks), "hash order")
        n = Counter(r["verdict"] for r in group)
        line = (len(group), n["compatible"], n["incompatible"],
                n["ambiguous"] + n["granularity"], n["unassessed"])
        require(sum(line[1:]) == line[0], "verdict")
        values[task + "_row"] = " & ".join(map(str, line))
        for key, count in zip(("n", "compatible", "incompatible", "uncertain", "untested"), line):
            values[key] = values.get(key, 0) + count
    values.update(pages=len(taken - excluded), tables=len({r["table"] for r in data}),
                  excluded=len(excluded), eligible=frame["eligible_transfers"])
    return {(r["table"], r["index"], r["column"]): r for r in data if r["id"][0] in "RD"}


def roles(meta, excluded, values):
    data = read_review(meta, "roles", "subject", "object")
    for r in data:
        require(page(r) in excluded and r["subject"] != r["object"], "role population")
        votes, pairs = int(r["votes"]), int(r["pairs"])
        require(pairs // 2 < votes <= pairs and 0 <= int(r["self_pairs"]) <= pairs, "role vote")
    self_only = [r for r in data if r["released"] == "P17"]
    require(all(r["pairs"] == r["self_pairs"] for r in self_only), "P17 evidence")
    failures = [r for r in data if r["verdict"] == "incompatible"]
    values.update(roles=len(data), role_tables=len({r["table"] for r in data}),
                  role_pages=len({page(r) for r in data}),
                  votes=sum(int(r["votes"]) for r in data), pairs=sum(int(r["pairs"]) for r in data),
                  self_directions=len(self_only), self_pairs=sum(int(r["self_pairs"]) for r in self_only),
                  role_agreement=sum(r["first_read"] == r["second_read"] for r in data),
                  incompatible_tables=len({r["table"] for r in failures}),
                  incompatible_pages=len({page(r) for r in failures}),
                  conditional=sum(int(r["conditional"]) for r in failures))
    counts = Counter(r["verdict"] for r in data)
    require(set(counts) == {"incompatible", "uninformative", "ambiguous", "defensible"}, "role vocabulary")
    values.update({"role_" + key: n for key, n in counts.items()})


def checks(meta, excluded, values):
    data = read_review(meta, "checks", "row")
    proposals = [r for r in data if r["group"] == "proposal"]
    known = {(r["table"], r["row"], r["column"]): r[field]
             for filename, field in (("review", "assigned"), ("veto", "proposal"))
             for r in rows(filename)}
    require({coordinate(r): r["released"] for r in proposals} == known, "proposal inventory")
    require(all(r["released"] == r["proposed"] for r in proposals), "grouped choices")
    forms = Counter(r["form"] for r in proposals)
    changed = [r for r in data if r["group"] == "changed"]
    disputed = {coordinate(r): r["released"] for r in data if r["group"] == "disputed"}
    for r in data:
        if r["group"] != "proposal":
            require(page(r) in excluded, "known name")
        if r["group"] == "changed":
            require(r["prior"] != r["released"], "retained original ID")
            if r["review"] == "replacement":
                require(r["released"] == r["proposed"] and r["released"].startswith("Q"), "replacement")
            elif r["review"].startswith("abstention"):
                require(r["released"] == "UNKNOWN", "abstention")
            else:
                require(r["review"] == "excluded" and not r["released"], "withdrawal")
        if r["group"] == "disputed":
            require(r["prior"] == r["released"] and r["review"] == "incompatible", "disputed ID")
    values.update(proposals=len(proposals), proposal_tables=len({r["table"] for r in proposals}),
                  forms=len(forms), largest=max(forms.values()), corrected=len(changed), disputed=len(disputed),
                  replaced=sum(r["review"] == "replacement" for r in changed),
                  unknown=sum(r["released"] == "UNKNOWN" for r in changed),
                  removed=sum(not r["released"] for r in changed))
    return disputed


def recurrence(meta, sampled, disputed, values):
    data = read_review(meta, "cells", "row")
    repeated = {coordinate(r): r["released"] for r in data}
    require({coordinate(r): r["released"] for r in data if r["family"] == "disputed"} == disputed,
            "disputed coordinates")
    overlap = set(sampled) & set(repeated)
    for r in data:
        earlier = sampled.get(coordinate(r))
        require(r["sample"] == (earlier["id"] if earlier else ""), "sample overlap")
        if earlier:
            require(earlier["released"] == r["released"] and earlier["verdict"] == "incompatible",
                    "overlapping judgment")
        if r["family"] == "manufacturer":
            require(1978 <= int(r["year"]) <= 2000, "manufacturer year")
    require(overlap == {k for k, r in sampled.items() if r["verdict"] == "incompatible"}, "CEA overlap")
    c = meta["country_column"]
    wine = {(c["table"], str(i), str(c["column"])): q for i, q, country, _ in c["records"]
            if q != country and q != "UNKNOWN"}
    require(wine == {coordinate(r): r["released"] for r in data if r["family"] == "country"}, "country cases")
    m = Counter(r["method"] for r in data)
    temporal = sum(r["family"] == "manufacturer" for r in data)
    values.update(priority=len(data), temporal=temporal, identity=len(data) - temporal, overlap=len(overlap),
                  priority_tables=len({r["table"] for r in data}), priority_pages=len({page(r) for r in data}),
                  wine=len(wine), wine_rows=len(c["records"]), wine_support=sum(z[3] for z in c["records"]),
                  repeat=m["column_repeat"], title=m["title"], redirect=m["redirect"])


def results():
    meta = json.loads((HERE / "semantic.json").read_bytes())
    report = json.loads((HERE / "report.json").read_bytes())
    task_files = {f"{kind}/{task}_mammotab_{kind}.csv" for kind in ("gt", "target")
                  for task in ("CEA", "CTA", "CPA")}
    require(meta["archive_sha256"] == report["sha256"]
            and meta["output_sha256"] == {k: report["output_sha256"][k] for k in task_files},
            "archive or task digests")
    require(meta["frame"]["tables"] == report["counts"]["tables"]
            and meta["frame"]["transfers"] == report["assigned_item_statuses"]["column_repeat"],
            "sampling frame")
    excluded = set(meta["excluded_pages"])
    require(len(excluded) == len(meta["excluded_pages"]), "duplicate exclusion")
    values = {}
    sampled = sample(meta, excluded, values)
    roles(meta, excluded, values)
    disputed = checks(meta, excluded, values)
    recurrence(meta, sampled, disputed, values)
    require(values["proposals"] == report["assigned_item_statuses"]["column_evidence"],
            "proposal count")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    lines = []
    for key, value in sorted(results().items()):
        text = f"{value:,}" if isinstance(value, int) else value
        lines.append(r"\expandafter\def\csname mt@sem_" + key + r"\endcsname{" + text + "}")
    args.output.write_text("\n".join(lines) + "\n", encoding="ascii")


if __name__ == "__main__":
    main()
