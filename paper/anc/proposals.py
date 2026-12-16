"""Audit the historical veto control against the deterministic release.

python proposals.py                       # tabulate the included records
python proposals.py --replay PROJECT_ROOT # reannotate all 987 affected tables

Replay needs the frozen generator, local graph, catalog and run records under
work/gguf-finale. It reads stored inputs, accepts every deterministic proposal
and compares projected task rows against the actual model-assisted records.
It never calls the model or changes a dataset. The TSV is a retrospective
documentary assessment by Codex with the proposals visible. Neither mode
executes that assessment or treats agreement as an accuracy measurement.
"""
import argparse
from collections import Counter, defaultdict
from contextlib import closing
import csv
from hashlib import sha256
import json
from pathlib import Path
import sqlite3
import sys
import zlib

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def require(test, message):
    if not test:
        raise ValueError(message)


def keyed(path, fields, delimiter):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        result = {}
        for record in csv.DictReader(stream, delimiter=delimiter):
            name, row, col = (record[k] for k in fields)
            key = name, int(row), int(col)
            require(key not in result, f"Repeated coordinate {key}")
            result[key] = record
    return result


def replay(root, release):
    if not __debug__:
        raise RuntimeError("Run the archived generator with assertions enabled")
    run = root.resolve() / "work/gguf-finale"
    raw, results = run / "raw", run / "results"
    files = [raw / "decisioni.json", raw / "modello.sqlite", raw / "aggiunte.json",
             results / "riesame_253.csv", results / "riscontro_grafo.csv",
             run / "app/utilities/disambiguation.py"]
    digests = {f.name: sha256(f.read_bytes()).hexdigest() for f in files}
    require(digests["decisioni.json"] == release["selection"]["trace_sha256"] and
            digests["disambiguation.py"] == release["gguf_experiment"]["resolver_sha256"],
            "Unexpected trace or resolver")

    # Use the same candidate and type rules as the frozen generator.
    sys.path.insert(0, str(run / "source"))
    from ripristino import Restauratore, needs_siblings
    from coordinate import coordinates
    from utilities.disambiguation import LocalDisambiguator, name_key
    from utilities.release_quality import exclusion_reason
    from utilities.semtab import annotation_rows

    class AlwaysAccept(LocalDisambiguator):
        def __init__(self, index):
            self._describe = lambda q: index.describe(q, "en")
            self._names = lambda q: {name_key(s) for s in index.names(q, "en")}
            self._sports = index.sports
            self._occupations = index.occupations

        def _confirm(self, evidence):
            prompt = json.dumps(evidence, ensure_ascii=False).encode()
            self.digest = sha256(prompt).hexdigest()
            return True

        def choose(self, *args):
            self.digest = ""
            q = super().choose(*args)
            r = next(self.trace)
            require(json.loads(json.dumps(args)) == r["call"] and q == r["proposal"]
                    and self.digest == r["prompt_sha256"], f"Different proposal at {r['name']}")
            return q

    def project(name, t, props):
        task_rows = {}
        for task, row in annotation_rows(name, t, props):
            key = (task, *row[1:-1])
            require(key not in task_rows, f"Duplicate target {name} {key}")
            task_rows[key] = row[-1].split("/")[-1]
        return task_rows

    def coord(r):
        return r["name"], r["row"], r["column"]

    pilot, graph = (set(keyed(f, ("id", "riga", "colonna"), ",")) for f in files[3:5])
    records = read(files[0])
    universe = {coord(r) for r in records}
    require(len(records) == len(universe) and (pilot | graph) <= universe, "Trace mismatch")
    traces = defaultdict(list)
    for record in records:
        traces[record["name"]].append(record)
    extras = read(files[2])
    scopes, changes, contexts, descriptions = Counter(), [], [], {}
    uri = files[1].as_uri() + "?mode=ro&immutable=1"
    with closing(sqlite3.connect(uri, uri=True)) as db, Restauratore() as engine:
        resolver = AlwaysAccept(engine.index)
        engine.annotator.disambiguator = resolver
        for name, calls in traces.items():
            if name in extras:
                ident, table, props = extras[name]
            else:
                blob, = db.execute("SELECT record FROM predizioni WHERE name=?", (name,)).fetchone()
                ident, table, props = json.loads(zlib.decompress(blob))
            require(ident == name and not needs_siblings(table)
                    and name not in engine.annotator.plans, f"Cannot replay {name} alone")
            inputs = list(coordinates(engine.annotator, table))
            require(inputs == [(r["row"], r["column"], r["call"]) for r in calls],
                    f"Candidate coordinates differ for {name}")
            resolver.trace = iter(calls)
            (out_name, fresh, new_props), = engine.reannotate([(name, table)])
            require(out_name == name and next(resolver.trace, None) is None
                    and fresh["text"] == table["text"], f"Replay mismatch for {name}")
            reason = exclusion_reason(fresh)
            require(reason == exclusion_reason(table), f"Admission changed for {name}")
            scope = "excluded" if reason else ("added" if name in extras else "common")
            require(all(r["scope"] == scope for r in calls), f"Scope mismatch for {name}")
            scopes[scope] += 1
            if reason:
                continue
            before = project(name, table, {(a, b): p for a, b, p in props})
            after = project(name, fresh, new_props)
            require(before.keys() == after.keys(), f"Target change for {name}")
            for key, old in before.items():
                if old != after[key]:
                    changes.append([name, *key, old, after[key]])
            for r in calls:
                if r["outcome"] == "veto":
                    i = len(table["header"]) + r["row"]
                    options = r["call"][0]
                    descriptions.update({q: list(resolver._describe(q)) for q in options})
                    contexts.append([*coord(r), r["title"], table["text"][i], options])

    prompt_ids = sorted({r["prompt_sha256"] for r in records if r["proposal"]})
    proposals = [[*coord(r), r["proposal"], r["outcome"], prompt_ids.index(r["prompt_sha256"])]
                 for r in records if r["proposal"]]
    return dict(input_sha256=digests, tables=dict(scopes), requests=len(records),
                pilot=sorted(map(list, pilot)), graph=sorted(map(list, graph)),
                proposal_fields=["table", "body_row", "column", "item", "outcome", "prompt_group"],
                proposals=proposals, changes_from_gguf=changes,
                veto_fields=["table", "body_row", "column", "page", "body_cells", "candidate_ids"],
                veto_context=contexts, candidate_labels=descriptions)


def summary(data, release, counts):
    fields = ("table", "row", "column")
    review = keyed(HERE / "review.tsv", fields, "\t")
    veto = keyed(HERE / "veto.tsv", fields, "\t")
    accepted, refused = {}, {}
    decisions = {}
    for name, row, col, q, outcome, group in data["proposals"]:
        key = name, row, col
        require(key not in accepted and key not in refused, f"Repeated proposal {key}")
        require(decisions.setdefault(group, outcome) == outcome, "Conflicting decisions")
        {"confirmed": accepted, "veto": refused}[outcome][key] = q
    require(accepted == {k: v["assigned"] for k, v in review.items()} and
            refused == {k: v["proposal"] for k, v in veto.items()}, "Review mismatch")
    require({tuple(r[:3]) for r in data["veto_context"]} == refused.keys(), "Missing veto context")
    for name, row, col, title, cells, options in data["veto_context"]:
        q = refused[name, row, col]
        require(q in options and cells[col] == data["candidate_labels"][q][0] and title,
                f"Check veto referent at {name}")
    require(set(refused.values()) <= set(accepted.values()), "New item among vetoes")
    tables = data["tables"]
    selection = release["selection"]
    require(tables["common"] == selection["retained"]["llm_tables"] and
            tables["added"] == release["comparison"]["tables"]["added"] and
            tables["added"] + tables["excluded"] == selection["excluded"]["tables_with_calls"]
            and data["requests"] == release["gguf_experiment"]["attempts_including_rejected"],
            "Different request population")
    cea, cta = {}, []
    for name, task, *idx, old, new in data["changes_from_gguf"]:
        require(old == "UNKNOWN" and new.startswith("Q"), "Unexpected label change")
        if task == "CEA":
            cea[(name, *idx)] = new
        else:
            require(task == "CTA", "Unexpected CPA change")
            cta.append([name, *idx, new])
    require(cea == refused and len(data["changes_from_gguf"]) == len(cea) + len(cta),
            "CEA changes differ from vetoes")
    pilot, graph = (set(map(tuple, data[k])) for k in ("pilot", "graph"))
    overlap = {name: [len(pool), len(pool & accepted.keys()), len(pool & refused.keys())]
               for name, pool in [("pilot", pilot), ("graph", graph),
                                  ("both", pilot & graph), ("either", pilot | graph)]}
    items = counts["item_linked"] + counts["item_unlinked"]
    classes = counts["CTA"] - counts["untyped_candidates"] - counts["untyped_empty"]
    archive = release["rule_comparison"]["tasks"]
    d = release["corrections"]["deltas"]
    require(items == archive["CEA"]["assigned"] - d["CEA_Q_absent"] - d["CEA_Q_UNKNOWN"]
            and classes == archive["CTA"]["assigned"] - d["CTA_Q_UNKNOWN"]
            and len(accepted) + len(refused) == release["column_evidence_experiment"]["links"]
            and release["llm_model"] is None and release["column_evidence_experiment"]["inferences"] == 0,
            "The reference must be the deterministic archive")
    return dict(replayed_tables=sum(tables.values()), requests=data["requests"],
                proposals=len(accepted) + len(refused), vetoes=len(refused),
                unique_prompts=dict(Counter(decisions.values())),
                veto_by_item=dict(Counter(refused.values())),
                veto_evidence=dict(Counter(r["basis"] for r in veto.values())),
                overlap_fields=["requests", "confirmed", "veto"], development_overlap=overlap,
                rules_release=dict(tables=counts["tables"], cea_targets=counts["CEA"],
                                    items=items, unknown=counts["CEA"] - items - counts["nil"],
                                    nil=counts["nil"], typed_columns=classes, cpa=counts["CPA"]),
                additional_cta=cta)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--replay", type=Path, help="Local project with generator and frozen records")
    args = cli.parse_args()
    saved = read(HERE / "proposals.json")
    release = read(HERE / "release.json")
    if args.replay:
        require(saved == replay(args.replay, release), "Reannotation differs from included records")
    print(json.dumps(summary(saved, release, read(HERE / "report.json")["counts"]), indent=2))
