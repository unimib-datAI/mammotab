"""Sensitivity of the deterministic resolver to the available column evidence.

Without arguments, tabulate the coordinate ledger. With --replay ROOT,
reconstruct the requests from the archived generation and repeat the tests.
The interventions operate at the resolver boundary, after type scoring.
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
import sys
import zlib

HERE = Path(__file__).resolve().parent
FIELDS = ("table row column scope eligible first_unique different_set selected "
          "reversed_candidates reversed_examples reversed_both last no_examples no_heading_caption").split()
MODES = FIELDS[8:]
CHANGES = "mode table task first column reference variant".split()
CONDITIONS = ["none", "last", "no_examples", "no_heading_caption"]


def project(name, t, props):
    from utilities.semtab import annotation_rows
    from utilities.release_quality import exclusion_reason
    if exclusion_reason(t):
        return {}
    result = {}
    for task, row in annotation_rows(name, t, props):
        key = (name, task, "" if task == "CTA" else str(row[1]), str(row[-2]))
        require(key not in result, key)
        result[key] = row[-1].split("/")[-1]
    return result


def compare(engine, name, table, props, rows):
    """Propagate only changed answers. Re-run admission and project all task rows."""
    reference = project(name, table, props)
    original = engine.annotator.disambiguator
    changes = []
    for mode in CONDITIONS:
        answers = [r[FIELDS.index(mode)] if mode != "none" else "" for r in rows]
        if answers == [r[FIELDS.index("selected")] for r in rows]:
            continue

        class Fixed:
            status = original.status
            MAX_CANDIDATES = original.MAX_CANDIDATES

            def choose(self, options, *context):
                q = next(replies)
                require(not q or q in options, name)
                return q

        replies = iter(answers)
        engine.annotator.disambiguator = Fixed()
        try:
            (ident, fresh, rel), = engine.reannotate([(name, table)])
        finally:
            engine.annotator.disambiguator = original
        require(ident == name and next(replies, None) is None and rel == props, name)
        for row, q in zip(rows, answers, strict=True):
            i, j = int(row[1]), int(row[2])
            require(fresh["entity"][len(fresh["header"])+i][j] == q, name)
        variant = project(name, fresh, rel)
        for key in sorted(reference.keys() | variant.keys()):
            a, b = reference.get(key, "-"), variant.get(key, "-")
            if a != b:
                changes.append([mode, *key, a, b])
    return changes



def require(test, message):
    if not test:
        raise ValueError(message)


def read(path):
    return json.loads(path.read_bytes())


def replay(root):
    require(__debug__, "Keep generator assertions enabled")
    run = root.resolve() / "work/regole"
    raw, out = run / "raw", run / "results"
    sys.path.insert(0, str(run / "source"))
    from ripristino import Restauratore, preannotation, needs_siblings
    from coordinate import coordinates
    from utilities import disambiguation
    from utilities.tables import body
    from utilities.wikidata_annotations import PROPERTY_DERIVED_STATUSES
    from utilities.release_quality import exclusion_reason
    stats = read(out / "decisions.json")
    db_path = raw / "rules.sqlite"
    for path, expected in ((raw / "decisioni.json", stats["audit_sha256"]),
                           (raw / "aggiunte.json", read(out / "ammissioni.json")["sha256"]),
                           (db_path, stats["database_sha256"]),
                           (Path(disambiguation.__file__), stats["resolver_sha256"])):
        require(sha256(path.read_bytes()).hexdigest() == expected, f"Unexpected input {path}")
    require(stats["inferences"] == 0 and "llama_cpp" not in sys.modules, "Model in deterministic run")
    groups = defaultdict(list)
    for record in read(raw / "decisioni.json"):
        groups[record["name"]].append(record)
    extras = read(raw / "aggiunte.json")
    rows, changes = [], []
    uri = db_path.as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db, Restauratore() as engine:
        ann = engine.annotator
        rules = ann.disambiguator = disambiguation.ColumnEvidence(engine.index, "en")
        for name, calls in groups.items():
            if name in extras:
                ident, table, props = extras[name]
            else:
                blob, = db.execute("SELECT record FROM predizioni WHERE name=?", (name,)).fetchone()
                ident, table, props = json.loads(zlib.decompress(blob))
            require(ident == name and not needs_siblings(table) and name not in ann.plans, name)
            expected = [(d["row"], d["column"], d["call"]) for d in calls]
            require(list(coordinates(ann, table)) == expected, f"Request reconstruction {name}")
            (ident, fresh, rel), = engine.reannotate([(name, table)])
            require(ident == name and fresh == table and rel == {(i,j):p for i,j,p in props},
                    f"Full reannotation mismatch in {name}")
            scope = "excluded" if exclusion_reason(table) else ("added" if name in extras else "common")
            t = preannotation(table)
            cells = body(t, "text")
            headers = t["header"][-1] if t["header"] else ("",) * len(cells[0])
            matches = ann._table_matches(t, cells, body(t, "link"), headers, t["source"]["title"])
            start = len(rows)
            for d in calls:
                i, j = d["row"], d["column"]
                options, mention, header, caption, context = d["call"]
                examples, items = [], []
                for k, row in enumerate(matches):
                    ids, status = row[j]
                    if len(ids) == 1 and status != "label" and status not in PROPERTY_DERIVED_STATUSES:
                        items.append(ids[0])
                        examples.append(f"{cells[k][j]} ({ids[0]})")
                require(context == examples[:4] and d["scope"] == scope, f"Example mismatch {name}")
                if (name, i, j) == ("enwiki-37874858-3", 2, 1):
                    # Check the granularity example in the text against the frozen index.
                    require(header == "Driver" and mention == "Evgeny Novikov" and
                            items == ["Q368793", "Q975283"] and "Q513702" in options and
                            all(set(engine.index.sports(q)) == {"Q5386"} for q in items)
                            and set(engine.index.sports("Q513702")) == {"Q7856"}
                            and all("Q10842936" in engine.index.occupations(q) for q in items + ["Q513702"]),
                            "Different Driver example")
                chosen = rules.choose(options, mention, header, caption, context)
                require(chosen == d["selected"] == table["entity"][len(t["header"])+i][j], name)
                variants = [rules.choose(o, mention, header, caption, ctx) for o, ctx in (
                    (options[::-1], context), (options, context[::-1]), (options[::-1], context[::-1]),
                    (options, examples[-4:]), (options, []))]
                variants.append(rules.choose(options, mention, "", "", context))
                require(all(not q or q in options for q in variants), name)
                rows.append([name, str(i), str(j), scope, str(len(items)), str(len(set(items[:4]))),
                             str(int(set(items[:4]) != set(items[-4:]))), chosen, *variants])
            changes.extend(compare(engine, name, table, rel, rows[start:]))
    require(len(rows) == stats["all_attempts_including_rejected"] and "llama_cpp" not in sys.modules,
            "Incomplete deterministic replay")
    return rows, changes


def impacts(changes, rows):
    scope = {r[0]:r[3] for r in rows}
    totals = {m:Counter() for m in CONDITIONS}
    removed = {m:set() for m in CONDITIONS}
    seen = set()
    by_cell = {(r[0], r[1], r[2]): r for r in rows}
    for mode, name, task, first, col, old, new in changes:
        coord = mode, name, task, first, col
        require(coord not in seen and task in ("CEA", "CTA") and old != new and mode in totals, coord)
        seen.add(coord)
        require(name in scope and col.isdigit() and (first.isdigit() if task == "CEA" else not first)
                and all(re.fullmatch(r"Q[1-9][0-9]*|NIL|UNKNOWN|-", q) for q in (old, new)), coord)
        if task == "CEA" and new != "-":
            r = by_cell[name, first, col]
            alt = r[FIELDS.index(mode)] if mode != "none" else ""
            require((old, new) == (r[7] or "UNKNOWN", alt or "UNKNOWN"), coord)
        if "-" in (old, new):
            require(new == "-" and scope[name] == "added", coord)
            removed[mode].add(name)
        totals[mode][task + "_targets"] += int(old == "-") - int(new == "-")
        totals[mode][task + "_assigned"] += int(new.startswith("Q")) - int(old.startswith("Q"))
    for mode, names in removed.items():
        totals[mode]["tables"] = -len(names)
    require(all(["no_examples", "enwiki-37874858-3", task, i, "1", "UNKNOWN", q] in changes
                for task, i, q in [("CEA", "2", "Q513702"), ("CTA", "", "Q5")]),
            "Missing changes for the Driver example")
    for r in rows:
        t, i, j, _, *rest = r
        for mode in CONDITIONS:
            new = r[FIELDS.index(mode)] if mode != "none" else ""
            require((r[7] != new or t in removed[mode]) == ((mode, t, "CEA", i, j) in seen),
                    f"Cell change mismatch {mode} {t} {i} {j}")
    return totals


def summary(rows, projected):
    proposals = read(HERE / "proposals.json")
    expected = {(t, i, j): q for t, i, j, q, *_ in proposals["proposals"]}
    chosen, seen, scope, counts = {}, set(), {}, Counter()
    changes = {key: Counter() for key in MODES}
    for row in rows:
        rec = dict(zip(FIELDS, row, strict=True))
        name = rec["table"]
        key = name, int(rec["row"]), int(rec["column"])
        require(key not in seen and scope.setdefault(name, rec["scope"]) == rec["scope"], str(key))
        seen.add(key)
        n, distinct = int(rec["eligible"]), int(rec["first_unique"])
        different = int(rec["different_set"])
        require(0 <= distinct <= min(4, n) and (distinct > 0) == (n > 0) and
                different in (0, 1) and (not different or n > 4), str(key))
        q = rec["selected"]
        if q:
            chosen[key] = q
        counts["more_than_four"] += n > 4
        counts["different_set"] += different
        counts["selected_different_set"] += bool(q) and different
        for mode, tally in changes.items():
            other = rec[mode]
            require(not other or re.fullmatch(r"Q[1-9][0-9]*", other), str(key))
            if mode == "last" and not different:
                require(other == q, f"Unchanged set, different outcome {key}")
            outcome = ("same_item" if q else "both_abstain") if q == other else (
                "lost" if not other else "gained" if not q else "switched")
            tally[outcome] += 1
    require(chosen == expected and Counter(scope.values()) == proposals["tables"]
            and len(rows) == proposals["requests"], "Different proposal population")
    return dict(impacts=impacts(projected, rows), requests=len(rows), tables=len(scope), selected=len(chosen), **counts,
                tables_selected=len({k[0] for k in chosen}),
                pages_selected=len({k[0].split("-")[1] for k in chosen}),
                top_two=sum(n for _, n in Counter(chosen.values()).most_common(2)),
                unique_items=len(set(chosen.values())), variants=changes)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--replay", type=Path)
    cli.add_argument("--output", type=Path, help="Save a new coordinate ledger during replay")
    args = cli.parse_args()
    if args.output and not args.replay:
        cli.error("--output requires --replay")
    if args.output:
        if args.output.name == "context_changes.tsv" or args.output.exists() or args.output.with_name("context_changes.tsv").exists():
            cli.error("Choose two unused, distinct paths for the output and context_changes.tsv")
        records, changes = replay(args.replay)
        result = summary(records, changes)
        with args.output.with_name("context_changes.tsv").open("x", encoding="ascii", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
            writer.writerow(CHANGES)
            writer.writerows(changes)
        with args.output.open("x", encoding="ascii", newline="") as stream:
            writer = csv.writer(stream, delimiter="\t", lineterminator="\n", quoting=csv.QUOTE_ALL)
            writer.writerow(FIELDS)
            writer.writerows(records)
    else:
        with (HERE / "context.tsv").open(encoding="ascii", newline="") as stream:
            reader = csv.reader(stream, delimiter="\t")
            require(next(reader) == FIELDS, "Unexpected columns")
            records = list(reader)
        with (HERE / "context_changes.tsv").open(encoding="ascii", newline="") as stream:
            reader = csv.reader(stream, delimiter="\t")
            require(next(reader) == CHANGES, "Unexpected change fields")
            changes = list(reader)
        if args.replay:
            require((records, changes) == replay(args.replay), "Replay differs from archived decisions")
        result = summary(records, changes)
    print(json.dumps(result, indent=2, sort_keys=True))
