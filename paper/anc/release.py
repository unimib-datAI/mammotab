"""Reconcile the rules release with the no-proposal baseline and historical GGUF control."""
import argparse
from collections import Counter
import csv
from datetime import datetime
import hashlib
from io import StringIO
from zipfile import ZipFile
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def require(test, message):
    if not test:
        raise ValueError(message)


def collect_inputs(root, manifest):
    """Reconcile the initial build's verified compressed inputs with the final manifest."""
    events = [json.loads(line) for line in (root / "eventi.jsonl").read_bytes().splitlines()]
    def sums(name):
        return {key: value for value, key in
                (line.split() for line in (root / name).read_text(encoding="ascii").splitlines())}
    def entry(event):
        return {"bytes": event["size"], "sha256": event["sha256"]}
    shards = [e for e in events if e["stage"] == "xml_verified"]
    wiki = {e["name"]: entry(e) for e in shards}
    wd, = (e for e in events if e["stage"] == "wikidata_verified")
    index, = (e for e in events if e["stage"] == "index_end")
    snapshot = manifest["wikidata_snapshot"]
    require(len(wiki) == len(shards) and sorted(wiki) == sorted(manifest["wikipedia_dumps"])
            and {name: info["sha256"] for name, info in wiki.items()} == sums("SHA256SUMS")
            and manifest["complete_wikipedia"] and not index["reused"]
            and sums("wikidata-20261123-sha1sums.txt")[snapshot] == wd["sha1"] == index["input_sha1"],
            "The verified input streams disagree with the release or source checksums")
    return dict(enwiki=dict(sorted(wiki.items())), wikidata=dict(name=snapshot, sha1=wd["sha1"], **entry(wd)),
                index=entry(index))


def collect_comparison(run, gen):
    """Keep the pre-proposal task marginals and paired changes to the GGUF control."""
    path = run / "confronto/confronto.json"
    comparison = read(path)
    old, new = comparison["baseline"], comparison["candidate"]
    require(all(new[k] == gen[k] for k in ("source", "sha256", "bytes", "statistics"))
            and all(entry["sha256"] == gen["output_sha256"][f"{part}/{task}_mammotab_{part}.csv"]
                    for task in ("CEA", "CTA", "CPA") for part, entry in new["tasks"][task].items())
            and old["statistics"]["llm_attempts"] == old["statistics"]["llm_links"] == 0,
            "Comparison does not match the pre-proposal and GGUF archives")
    baseline = {k: old[k] for k in ("source", "sha256", "tasks")}
    baseline["distinct_items"] = old["statistics"]["all_entities"]
    return dict(source="confronto/confronto.json", sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                baseline=baseline, tables=comparison["tables"],
                differences=comparison["differences_by_table_selection"])


def collect_selection(run, gen, rows):
    first = read(run / "selezione.json")["original_selection"]
    excluded = read(run / "esclusioni.json")
    inference = read(run / "inferenza.json")
    trace = (run.parent / "raw/decisioni.json").read_bytes()
    require(first["source_sha256"] == excluded["source_sha256"] == inference["checkpoint_sha256"]
            == gen["experiment"]["base_sha256"] and inference["resolver_sha256"] == gen["experiment"]["resolver_sha256"]
            and hashlib.sha256(trace).hexdigest() == inference["audit_sha256"], "Mismatched selection records")
    scopes = {k: Counter() for k in ("common", "added", "excluded")}
    prompts = {k: Counter() for k in ("confirmed", "veto")}
    positions, accepted = set(), {}
    for r in json.loads(trace):
        key = r["name"], r["row"], r["column"]
        outcome, prompt = r["outcome"], r["prompt_sha256"]
        require(key not in positions and bool(prompt) == bool(r["proposal"]) == (outcome in prompts)
                and bool(r["selected"]) == (outcome == "confirmed"), "Invalid resolver trace")
        positions.add(key)
        scopes[r["scope"]][outcome] += 1
        if prompt:
            prompts[outcome][prompt] += 1
        if r["selected"]:
            accepted[key] = r["selected"]
    require(accepted == {(r[0], int(r[1]), int(r[2])): r[3] for r in rows}
            and not prompts["confirmed"].keys() & prompts["veto"].keys()
            and sum(scopes.values(), Counter()) == inference["all_outcomes"],
            "Model decisions differ from the review or repeat a prompt with conflicting outcomes")
    # Key = calls per unique prompt, value = number of prompts with that multiplicity.
    histograms = {k: {str(n): count for n, count in sorted(Counter(v.values()).items())}
                  for k, v in prompts.items()}
    return dict(trace_sha256=inference["audit_sha256"], retained=first["counts"],
                excluded=excluded["total"], outcomes=scopes, prompt_multiplicity=histograms)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def read_tsv(path):
    with path.open(encoding="utf-8", newline="") as src:
        return list(csv.DictReader(src, delimiter="\t"))


def collect_control(work):
    """The historical GGUF export is the comparison arm, not the primary archive."""
    run = work / "gguf-finale/results"
    review = work / "verifica-semantica/results/verifica_213.csv"
    manifest = read(run / "manifest.json")
    gen = read(run / "generazione.json")
    eq = read(run / "verifica_equivalenze.json")
    order = read(run / "ordine.json")
    start = read(run / "selezione.json")["original_selection"]["start"]
    require(gen["sha256"] == eq["sha256"] and gen["output_sha256"] == eq["output_sha256"]
            and gen["experiment"] == manifest["gguf_experiment"]
            and gen["experiment"]["model_sha256"] == order["model_sha256"]
            and eq["cea_equivalences"] == manifest["cea_equivalences"]
            and digest(review.read_bytes()) == eq["semantic_review_sha256"],
            "Mismatched GGUF run or review")
    outcomes = {"diretto": "direct", "contestuale": "contextual", "probabile doppio QID": "alternate"}
    with review.open(encoding="utf-8-sig", newline="") as src:
        rows = [[r["tabella"], r["riga"], r["colonna"], r["qid_gguf"], r["qid_revisione"],
                 r["qid_alternativo"], outcomes[r["esito"]], r["gruppo"], r["fonte_principale"]]
                for r in csv.DictReader(src)]
    require(rows == [list(r.values()) for r in read_tsv(HERE / "review.tsv")],
            "Published confirmation ledger differs from original review")
    bundle = work / "rilascio/mammotab-2026-v3.0-alpha-reproduction.zip"
    control = dict(source=gen["source"], sha256=gen["sha256"], bytes=gen["bytes"],
                   llm_model=manifest["llm_model"], task_sha256=gen["output_sha256"],
                   distinct_items=gen["statistics"]["all_entities"],
                   code_bundle=dict(name=bundle.name, sha256=digest(bundle.read_bytes())),
                   selection_start_utc=start, export_completed_utc=gen["completed_utc"],
                   order_check_start_utc=order["start"], order_check_end_utc=order["end"])
    return dict(gguf_control=control, gguf_experiment=manifest["gguf_experiment"],
                model_revision=read(run / "gguf-generatore.json")["model_revision"],
                comparison=collect_comparison(run, gen), selection=collect_selection(run, gen, rows),
                reversed_candidates=order["dataset_order_reversed"], review_sha256=eq["semantic_review_sha256"])


def collect_bundle(root, inputs, exp):
    """Verify all source members and compare the input inventory with the original hash log."""
    path = root / "results/mammotab-en-2026-11-01-rules-source.zip"
    with ZipFile(path) as z:
        source_raw = z.read("sources.sha256")
        input_raw = z.read("work/regole/input.sha256")
        sources = {p: h for h, p in (line.split(None, 1) for line in source_raw.decode().splitlines())}
        require(len(sources) == len(source_raw.splitlines()) == len(z.namelist()) - 1
                and len(z.namelist()) == len(set(z.namelist()))
                and all(digest(z.read(p)) == h for p, h in sources.items())
                and sources["work/regole/app/utilities/disambiguation.py"] == exp["resolver_sha256"]
                and sources["utilities/disambiguation.py"] == exp["resolver_sha256"],
                "Frozen generator or source inventory mismatch")
    frozen = {p: h for h, p in (line.split(None, 1) for line in input_raw.decode().splitlines())}
    verified = [line.split() for line in (root / "logs/inputs.log").read_text().splitlines()]
    require(input_raw == (root / "input.sha256").read_bytes()
            and len(verified) == len(frozen) == len(input_raw.splitlines())
            and {r[2]: r[4] for r in verified if r[3] == "True"} == frozen
            and {Path(k).name: v for k, v in frozen.items() if k.endswith(".xml.bz2")}
            == {name: v["sha256"] for name, v in inputs["enwiki"].items()}
            and {inputs["index"]["sha256"], exp["base_sha256"]} <= set(frozen.values()),
            "Input log inconsistent with the frozen source kit")
    inventories = {name: dict(files=len(raw.splitlines()), sha256=digest(raw))
                   for name, raw in (("sources.sha256", source_raw), ("input.sha256", input_raw))}
    return dict(name=path.name, sha256=digest(path.read_bytes()), inventories=inventories,
                xml_lookup_files={n: sources["work/qualita/compare/" + n]
                                  for n in ("titoli_osservati.csv", "aggiunte.csv")})


def collect_rules(work, gen, check, repeat):
    root = work / "regole"
    first = read(root / "results/selezione.json")["original_selection"]
    excluded = read(root / "results/esclusioni.json")
    decision = read(root / "results/decisions.json")
    trace = (root / "raw/decisioni.json").read_bytes()
    records = json.loads(trace)
    historical = read(work / "gguf-finale/raw/decisioni.json")
    exp = gen["experiment"]
    require(first["source_sha256"] == excluded["source_sha256"] == decision["checkpoint_sha256"]
            == exp["base_sha256"] and digest(trace) == decision["audit_sha256"]
            and all(decision[k] == exp[k] for k in ("resolver_sha256", "policy", "attempts", "links",
                                                    "outcomes", "inferences", "runtime", "seed")),
            "Inconsistent deterministic execution records")
    scopes = {k: Counter() for k in ("common", "added", "excluded")}
    assigned, changed = {}, {}
    for r, old in zip(records, historical, strict=True):
        require(all(r[k] == old[k] for k in ("name", "row", "column", "scope", "call", "signature", "cta_off"))
                and r["selected"] == old["proposal"]
                and r["outcome"] == ("assigned" if r["selected"] else "insufficient"),
                "Inputs or proposed items differ between arms")
        scopes[r["scope"]][r["outcome"]] += 1
        key = r["name"], r["row"], r["column"]
        if r["selected"]:
            assigned[key] = (r["selected"], "llm" if old["selected"] else "unresolved")
        if r["selected"] != old["selected"]:
            require(not old["selected"] and r["scope"] == "common", "Unexpected CEA change")
            changed[("CEA", *key)] = r["selected"]
        if r["cta_on"] != old["cta_on"]:
            require(not old["cta_on"] and r["scope"] == "common", "Unexpected CTA change")
            changed["CTA", r["name"], None, r["column"]] = r["cta_on"]
        del r["seconds"]
    stable = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    file = root / "verification/rule_assignments.tsv"
    ledger = read_tsv(file)
    changes = read_tsv(root / "verification/changes.tsv")
    require(len(ledger) == len(assigned) == check["comparisons"]["column_evidence_links"]
            and {(r["table"], int(r["row"]), int(r["column"])): (r["qid"], r["previous_status"])
                 for r in ledger} == assigned
            and len(changes) == len(changed)
            and {(r["task"], r["table"], int(r["row"]) if r["row"] else None, int(r["column"])): r["rules"]
                 for r in changes if r["gguf"] == "UNKNOWN"} == changed
            and digest(stable) == repeat["decisions_excluding_timing_sha256"]
            and sum(scopes.values(), Counter()) == decision["all_outcomes"],
            "Paired archive changes or repeatability logs differ from the trace")
    return dict(trace_sha256=decision["audit_sha256"], retained=first["counts"],
                excluded=excluded["total"], outcomes=scopes, assignment_sha256=digest(file.read_bytes()),
                tables=len({k[0] for k in assigned}), pages=len({k[0].split("-")[1] for k in assigned}),
                distinct_items=len({v[0] for v in assigned.values()}))


def collect_checkpoint(work):
    """Distil local verification reports. Large archives are identified by their recorded digests."""
    root = work / "regole"
    run = root / "results"
    manifest = read(run / "manifest.json")
    gen = read(run / "generazione.json")
    check = read(root / "verification/verification.json")
    repeat = read(run / "repeatability.json")
    score = read(run / "test_cea_completo.json")
    sums = {p: h for h, p in (line.split(None, 1) for line in (root / "SHA256SUMS").read_text().splitlines())}
    for path, h in sums.items():
        if path == "results/" + gen["source"]:
            require(h == gen["sha256"] and (root / path).stat().st_size == gen["bytes"], "Archive mismatch")
        elif path != "results/da-rivedere.jsonl.gz":
            require(digest((root / path).read_bytes()) == h, f"Unexpected run file {path}")
    metadata = check["metadata"]
    require(metadata["experiment"] == gen["experiment"] == manifest["column_evidence_experiment"]
            and metadata["statistics"] == gen["statistics"]
            and metadata["cea_equivalences"] == gen["cea_equivalences"] == manifest["cea_equivalences"]
            and gen["quality"] == manifest["quality"]
            and gen["quality"]["quarantine_sha256"] == sums["results/da-rivedere.jsonl.gz"]
            and metadata["llm_model"] is manifest["llm_model"] is None
            and metadata["policy"] == manifest["column_evidence_policy"]
            and gen["output_sha256"] == check["rules"]["task_sha256"]
            and score["verified"] and score["simulated_alternatives"] == len(manifest["cea_equivalences"])
            and score["sha256_original"] == score["sha256_normalized"] == gen["output_sha256"]["gt/CEA_mammotab_gt.csv"],
            "Manifest, task digests, or equivalence checks disagree")
    corrections = root / "app/corrections"
    names = ("enwiki_20261101_title_conflicts.txt", "enwiki_20261101_additional_conflicts.txt")
    lists = [(corrections / name).read_bytes() for name in names]
    titles = sorted(line for raw in lists for line in raw.splitlines(keepends=True))
    require(len(titles) == len(set(titles)) == manifest["quality"]["title_conflicts"]
            and all(line.endswith(b"\n") and line.strip() for line in titles)
            and digest(b"".join(titles)) == manifest["quality"]["normalized_conflicts_sha256"],
            "Title exclusions differ from the release")
    source = work / ".esecuzione/work/da-zero"
    base = read(source / "tempi.json")
    base.pop("publication_status", None)
    inputs = collect_inputs(source, manifest)
    start = read(run / "selezione.json")["original_selection"]["start"]
    completed = gen["completed_utc"]  # assigned after closing and hashing the archive
    stamps = [s.split()[0] for s in (root / "logs/replay.log").read_text().splitlines()
              if s.startswith("2026-") and "T" in s.split()[0]]
    timing = dict(initial_build=base, selection_start_utc=start, export_completed_utc=completed,
                  selection_to_completion_s=(datetime.fromisoformat(completed) - datetime.fromisoformat(start)).total_seconds(),
                  export_start_utc=gen["start"], export_including_graph_checks_s=gen["export_with_graph_check_seconds"],
                  concurrent_replay_first_log_utc=stamps[0], concurrent_replay_last_log_utc=stamps[-1],
                  archive_comparison_s=check["elapsed_s"])
    data = {k: manifest[k] for k in ("quality", "llm_model", "column_evidence_policy",
                                    "column_evidence_experiment", "cea_equivalences")}
    data.update(sha256=gen["sha256"], source=gen["source"], bytes=gen["bytes"], inputs=inputs,
                code_bundle=collect_bundle(root, inputs, gen["experiment"]),
                title_lists=[dict(name=n, titles=len(raw.splitlines()), sha256=digest(raw))
                             for n, raw in zip(names, lists, strict=True)],
                index_schema=manifest["wikidata_index_version"], timing=timing,
                columns={k: gen["statistics"][k] for k in ("ne_cols", "lit_cols")},
                rule_selection=collect_rules(work, gen, check, repeat), repeatability=repeat,
                rule_comparison={k: v for k, v in check.items() if k != "metadata"},
                gguf_fields=["gguf_control", "gguf_experiment", "model_revision", "comparison",
                             "selection", "reversed_candidates", "review_sha256"],
                **collect_control(work))
    return data


def extraction_check(folder):
    """Compare the checkpoint projection with filtering after section recovery."""
    summary = read(folder / "cli.json")
    detail = read(folder / "cli-dettaglio.json")
    tables = {}
    for r in detail["dettagli"]:
        columns = r["colonne_eliminate_dalla_cli"]
        tests = r["uguaglianze"]
        require(r["righe_stesse_coordinate_xml"] and all(v for k, v in tests.items() if k != "target_col")
                and r["tabella"] not in tables, "Common XML fields or coordinates differ")
        tables[r["tabella"]] = {
            "revision": int(r["fonte"].split("oldid=")[1]),
            "rows": r["righe_corpo"], "target_col_changed": not tests["target_col"],
            "columns": [[c["indice_checkpoint"], c["qid_celle_checkpoint"],
                         {"costante": "constant", "oltre_meta_vuote": "sparse"}[c["ragione"]]]
                        for c in columns]}
    require(set(tables) == {x[0] for x in summary["differences"]}
            and len(tables) == summary["checked"]["text"] == detail["totali"]["tabelle"]
            and sum(c[1] for t in tables.values() for c in t["columns"]) == detail["totali"]["QID_eliminati"],
            "XML replay totals")
    return dict(matched=summary["checked"]["same"], differences=tables)


def collect(work):
    """Keep the original decision traces separate from the final corrected task streams."""
    import runpy
    project = runpy.run_path(str(HERE / "baseline.py"))["project"]
    data = collect_checkpoint(work)
    root = work / "regole-corrette"
    files = root / "results"
    gen, manifest = (read(files / name) for name in ("generazione.json", "manifest.json"))
    checked = read(root / "integrita/verified.json")
    kit = read(root / "qa/kit.json")
    final = read(root / "qa/finale.json")
    score = read(root / "qa/test_cea_completo.json")
    layout = read(root / "struttura/verifica-zip.json")["checked"]
    archive = files / gen["archive"]
    require(data["sha256"] == checked["old_sha256"] == gen["base_sha256"] == manifest["refinement"]["sha256"]
            and checked["sha256"] == gen["sha256"] == final["archive_sha256"]
            and final["full_checks_passed"] and score["verified"]
            and score["sha256_normalized"] == gen["tasks"]["CEA_gt"]["sha256"]
            and all(manifest[k] == data[k] for k in ("column_evidence_policy", "column_evidence_experiment",
                                                     "llm_model", "cea_equivalences"))
            and gen["tasks"] == manifest["tasks"] and gen["model"] is None
            and gen["statistics"]["llm_attempts"] == gen["statistics"]["llm_links"] == 0,
            "Final verification or generation record differs")
    pack = files / kit["archive"]
    require(digest(pack.read_bytes()) == kit["sha256"] == final["source_sha256"], "Correction kit digest")
    with ZipFile(pack) as bundle:
        records = [row.split(None, 1) for row in bundle.read("sources.sha256").decode().splitlines()]
        require(len(records) == kit["files_checked"] and all(digest(bundle.read(p)) == h for h,p in records),
                "Correction kit inventory")
    log = (files / "modifiche.jsonl").read_bytes()
    require(digest(log) == manifest["refinement"]["changes_sha256"], "Correction ledger")
    stream = StringIO()
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow("table excluded headers text replacements withheld properties year_veto".split())
    for line in log.splitlines():
        r = json.loads(line)
        changes = r["changes"]
        writer.writerow([r["table"], int(bool(r["excluded"])), int(r["headers"]), len(r["text"]),
                         sum(bool(x[3]) for x in changes), sum(not x[3] for x in changes),
                         len(r["removed"]), len(r["year_veto"])])
    ledger = stream.getvalue().encode("ascii")
    with (root / "integrita/task_changes.csv").open(newline="", encoding="utf-8-sig") as src:
        def kind(x):
            return "Q" if x.startswith("http") else "P" if x.startswith("P") else x or "absent"
        deltas = Counter("_".join((r["task"], kind(r["before"]), kind(r["after"])))
                         for r in csv.DictReader(src))
    with ZipFile(archive) as source:
        def blocks(name):
            with source.open(name) as stream:
                yield from iter(lambda: stream.read(1 << 20), b"")
        projections = project(blocks)
    data["checkpoint"] = {k: data[k] for k in ("source", "sha256", "bytes", "quality", "columns")}
    data.update(sha256=gen["sha256"], bytes=archive.stat().st_size, source=archive.name,
                quality=gen["quality"], columns={k: gen["statistics"][k] for k in ("ne_cols", "lit_cols")},
                projections=projections, correction_kit=kit,
                corrections=dict(verification=checked, changes=gen["changes"], layout=layout,
                                 extraction=extraction_check(root / "struttura"),
                                 deltas=dict(deltas), ledger_sha256=digest(ledger),
                                 start=gen["started"], workers=gen["workers"], seconds=gen["elapsed_seconds"]))
    (HERE / "refinements.tsv").write_bytes(ledger)
    return data


def correction_values(data, report):
    info, streams = data["corrections"], data["projections"]
    final = info["verification"]
    checks, tasks = final["checks"], final["tasks"]
    edits = read_tsv(HERE / "refinements.tsv")
    tables = {r["table"] for r in edits}
    block = {r["table"] for r in read_tsv(HERE / "context.tsv")}
    changes = info["changes"]
    totals = Counter()
    for r in edits:
        totals.update({k: int(v) for k,v in r.items() if k != "table"})
    require(final["old_sha256"] == data["checkpoint"]["sha256"] == report["final_refinement"]["sha256"]
            and final["sha256"] == report["sha256"] and final["archive"] == report["source"]
            and digest((HERE / "refinements.tsv").read_bytes()) == info["ledger_sha256"]
            and len(tables) == len(edits) == checks["projected_tables"] + checks["excluded"]
            and tables.isdisjoint(block) and len(block) == data["column_evidence_experiment"]["candidate_tables"]
            + data["rule_selection"]["outcomes"]["excluded"]["insufficient"]
            and checks["tables"] == report["counts"]["tables"]
            and changes == report["final_refinement"]["counts"]
            and totals["headers"] == changes["headers"] == checks["header_tables"]
            and totals["text"] == changes["text"] == checks["recovered_text"]
            and totals["properties"] == changes["removed"] == tasks["CPA"]["removed"]
            and totals["replacements"] == changes["replaced"]
            and totals["replacements"] + totals["withheld"] == changes["changes"]
            and totals["excluded"] == checks["excluded"]
            and {r["table"] for r in edits if r["excluded"] == "1"} == set(report["final_refinement"]["excluded_tables"])
            and totals["year_veto"] == checks["retired_draft_type"],
            "Correction ledger totals, provenance or table overlap")
    counts = report["counts"]
    for task, row in tasks.items():
        require(row["rows"] == counts[task] and row["rows"] + row["removed"] ==
                data["rule_comparison"]["tasks"][task]["rows"], "Incorrect number of retained targets")
        for side in ("gt", "target"):
            name = f"{side}/{task}_mammotab_{side}.csv"
            a = streams[name]
            require(a["sha256"] == report["output_sha256"][name] == row[side]
                    and a["rows"] == row["rows"], f"Wrong corrected task {name}")
            for mode in ("none", "veto"):
                v = a[mode]
                require(v["rows"] == row["rows"] - v["dropped"] == streams[f"gt/{task}_mammotab_gt.csv"][mode]["rows"]
                        and v["changed"] >= v["dropped"] and (side != "target" or v["changed"] == v["dropped"])
                        and (v["changed"] == 0) == (a["sha256"] == v["sha256"]), f"Invalid projection {name}")
    d = info["deltas"]
    require(d["CEA_Q_Q"] == totals["replacements"] and d["CEA_Q_UNKNOWN"] + d["CEA_Q_Q"] == tasks["CEA"]["relabelled"]
            and d["CEA_Q_UNKNOWN"] + checks["quarantined_cea_edits"] == totals["withheld"]
            and d["CEA_UNKNOWN_absent"] + d["CEA_Q_absent"] + d["CEA_NIL_absent"] == tasks["CEA"]["removed"]
            and d["CTA_Q_UNKNOWN"] == tasks["CTA"]["relabelled"]
            and d["CTA_UNKNOWN_absent"] == tasks["CTA"]["removed"]
            and d["CPA_P_absent"] == totals["properties"], "Incorrect task differences")
    raw = info["extraction"]
    diffs = raw["differences"]
    columns = [c for t in diffs.values() for c in t["columns"]]
    compared = raw["matched"] + len(diffs)
    require(compared == info["layout"]["tables_years"] + info["layout"]["tables_party"]
            and set(diffs) <= {r["table"] for r in edits if r["headers"] == "1"}
            and all(len({c[0] for c in t["columns"]}) == len(t["columns"]) > 0
                    and t["rows"] > 0 and t["revision"] > 0
                    and all(i >= 0 and 0 <= q <= t["rows"] and kind in ("constant", "sparse")
                            for i, q, kind in t["columns"]) for t in diffs.values()),
            "Section recovery and XML comparison")
    return dict(xml_compared=compared, xml_matched=raw["matched"], xml_changed=len(diffs),
                xml_columns=len(columns), xml_items=sum(c[1] for c in columns),
                xml_constant=sum(c[2] == "constant" for c in columns),
                xml_sparse=sum(c[2] == "sparse" for c in columns),
                corr_tables=len(edits), corr_headers=totals["headers"], corr_text=totals["text"],
                corr_removed=totals["properties"], corr_excluded=totals["excluded"],
                corr_classes=tasks["CTA"]["relabelled"], corr_years=info["layout"]["tables_years"],
                corr_party=info["layout"]["tables_party"], corr_workers=info["workers"],
                corr_kit=data["correction_kit"]["files_checked"], corr_seconds=f'{info["seconds"]:.2f}',
                verify_seconds=f'{final["seconds"]:.2f}')


def duration(seconds):
    hours, seconds = divmod(round(seconds), 3600)
    minutes, seconds = divmod(seconds, 60)
    return (f"{hours}~h " if hours else "") + f"{minutes}~min {seconds}~s"


def rule_values(data, report, rows):
    """Check the primary release, the matched GGUF arm and both decision ledgers."""
    rule, model = data["column_evidence_experiment"], data["gguf_experiment"]
    log, tests = data["rule_selection"], data["repeatability"]
    old_log = data["selection"]
    comparable = dict(old_log["retained"])
    comparable["candidate_tables"] = comparable.pop("llm_tables")
    require(data["llm_model"] is None and data["column_evidence_policy"] == rule["policy"]
            and rule["inferences"] == 0 and rule["runtime"] == "python-3.12.16"
            and all(rule[k] == model[k] for k in ("base", "base_sha256", "policy", "seed", "attempts",
                    "candidate_tables", "admissions", "attempts_including_rejected"))
            and log["retained"] == comparable and log["excluded"] == old_log["excluded"],
            "Rule and GGUF arms must have the same baseline, cohort and selection")
    common, added, rejected = (Counter(log["outcomes"][k]) for k in ("common", "added", "excluded"))
    retained = common + added
    require(added == {"assigned": rule["admissions"]} and rejected == old_log["outcomes"]["excluded"]
            and retained == rule["outcomes"] and retained.total() == rule["attempts"]
            and retained["assigned"] == rule["links"] == model["inferences"]
            and common.total() == log["retained"]["attempts"]
            and retained["insufficient"] == model["outcomes"]["insufficient"]
            and report["assigned_item_statuses"]["column_evidence"] == rule["links"]
            and not report["assigned_item_statuses"].get("llm"), "Rule counts do not match the replay")
    require(tests["variants"] == ["original", "reverse_candidates", "reverse_examples", "reverse_both"]
            and tests["isolated_run_identical"] and not tests["llama_cpp_loaded"]
            and tests["assigned"] == rule["links"] and tests["tables_with_assignments"] == log["tables"]
            and tests["insufficient"] == retained["insufficient"] + rejected["insufficient"]
            and tests["requests"] == tests["assigned"] + tests["insufficient"] == rule["attempts_including_rejected"]
            and tests["decisions_evaluated"] == len(tests["variants"]) * tests["requests"],
            "Invalid repeatability record")
    pair = data["rule_comparison"]
    control = data["gguf_control"]
    for arm, spec in (("rules", data["checkpoint"]), ("gguf", control)):
        require(pair[arm]["name"] == spec["source"] and pair[arm]["bytes"] == spec["bytes"]
                and pair[arm]["sha256"] == spec["sha256"], f"Wrong {arm} comparison input")
    c, totals = pair["comparisons"], report["counts"]
    require(c["tables"] == c["identical_csv"] == c["changed_json"] + c["identical_json"] == data["checkpoint"]["quality"]["kept"]
            and c["changed_json"] == c["attempt_tables"] == rule["candidate_tables"]
            and c["attempts"] == rule["attempts"] and c["tables_with_links"] == log["tables"]
            and c["original_llm_links"] == model["links"] and c["column_evidence_links"] == rule["links"]
            and c["new_llm_links"] == pair["duplicates"] == pair["out_of_range"] == pair["changed_targets"] == 0
            and control["distinct_items"] > 0, "Paired archive inventory mismatch")
    veto = read_tsv(HERE / "veto.tsv")

    def coordinate(r):
        return r["table"], int(r["row"]), int(r["column"])

    confirmed = {coordinate(r): r["assigned"] for r in rows}
    refused = {coordinate(r): r["proposal"] for r in veto}
    all_rules = confirmed | refused
    # Rebuild the archive verifier's ledger, including the previous status
    # and coordinate-specific CEA equivalences, from the two review files.
    equivalents = {coordinate(r): r["alternative"] for r in rows if r["alternative"]}
    stream = StringIO()
    writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
    writer.writerow("table row column qid previous_status equivalence".split())
    for key, item in sorted(all_rules.items()):
        writer.writerow([*key, item, "unresolved" if key in refused else "llm", equivalents.get(key, "")])
    require(digest(stream.getvalue().encode("ascii")) == log["assignment_sha256"]
            and len(all_rules) == len(rows) + len(veto) == rule["links"] and len(veto) == model["outcomes"]["veto"]
            and len({k[0] for k in all_rules}) == log["tables"]
            and len({k[0].split("-")[1] for k in all_rules}) == log["pages"]
            and len(set(all_rules.values())) == log["distinct_items"]
            and pair["additional_labels"] == {"CEA": len(veto), "CTA": 1, "CPA": 0},
            "Reviewed coordinates do not cover the deterministic assignments")
    for task, row in pair["tasks"].items():
        gt, target = (f"{p}/{task}_mammotab_{p}.csv" for p in ("gt", "target"))
        require(row["sha256"] == pair["rules"]["task_sha256"][gt]
                and row["restored_original_sha256"] == pair["gguf"]["task_sha256"][gt] == control["task_sha256"][gt]
                and row["target_sha256"] == pair["rules"]["task_sha256"][target]
                == pair["gguf"]["task_sha256"][target] == control["task_sha256"][target]
                and row["rows"] == row["assigned"] + row["unknown"] + row["nil"],
                f"{task} counts or digests differ between replays")
    d = data["corrections"]["deltas"]
    require(pair["tasks"]["CEA"]["assigned"] - d["CEA_Q_absent"] - d["CEA_Q_UNKNOWN"]
            == totals["item_linked"] + totals["item_unlinked"]
            and pair["tasks"]["CEA"]["nil"] - d["CEA_NIL_absent"] == totals["nil"]
            and pair["tasks"]["CTA"]["assigned"] - d["CTA_Q_UNKNOWN"]
            == totals["direct_none"] + totals["direct_below"] + totals["direct_meets"]
            and pair["tasks"]["CPA"]["assigned"] - d["CPA_P_absent"] == totals["CPA"], "Wrong task totals")
    return dict(common_assigned=common["assigned"], rule_assignments=rule["links"],
                rule_tables=log["tables"], rule_pages=log["pages"], rule_qids=log["distinct_items"],
                rule_trials=tests["decisions_evaluated"], rule_multi=tests["multiple_context_examples"],
                rule_inputs=data["code_bundle"]["inventories"]["input.sha256"]["files"],
                rule_sources=data["code_bundle"]["inventories"]["sources.sha256"]["files"])


def comparison_values(data, report):
    """Join the two archive comparisons via the matched GGUF arm.

    Both proposal conditions admitted the same additional tables and assigned
    the same labels there. Label differences occur only on shared tables.
    """
    model, comp, selection = data["gguf_experiment"], data["comparison"], data["selection"]
    baseline, tables = comp["baseline"], comp["tables"]
    retained, excluded = selection["retained"], selection["excluded"]
    counts = report["counts"]
    require(baseline["sha256"] == model["base_sha256"] and baseline["source"] == model["base"]
            and tables["old"] == tables["same_csv"] == retained["tables"]
            and tables["removed"] == tables["different_csv"] == 0
            and tables["added"] == model["admissions"] and tables["old"] + tables["added"] == data["checkpoint"]["quality"]["kept"]
            == tables["new"] and tables["old"] + excluded["tables"] == data["quality"]["input_tables"]
            and excluded["tables"] == excluded["replayed"] + excluded["blocked_before_qid_check"]
            + excluded["blocked_before_annotation"], "No-model table selection does not reconcile")

    scopes = selection["outcomes"]
    common, added, rejected = (Counter(scopes[k]) for k in ("common", "added", "excluded"))
    require(sum(common.values()) == retained["attempts"] and common + added == model["outcomes"]
            and added == {"confirmed": tables["added"]} and set(rejected) == {"insufficient"}
            and added["confirmed"] + rejected["insufficient"] == excluded["calls"] == excluded["tables_with_calls"]
            and retained["attempts"] + excluded["calls"] == model["attempts_including_rejected"]
            and retained["llm_tables"] + tables["added"] == model["candidate_tables"]
            and 0 < retained["llm_tables"] <= retained["screened_tables"] <= retained["multiple_raw"]
            and retained["multiple_raw"] <= retained["unresolved_linked"] + retained["reviewed_link"]
            and not retained.get("unresolved_unlinked", 0)
            and retained["attempts"] == sum(n for k, n in retained.items() if k.startswith("options_")),
            "The retained and reconsidered resolver requests do not reconcile")
    prompts = selection["prompt_multiplicity"]
    for outcome in ("confirmed", "veto"):
        hist = prompts[outcome]
        require(all(int(k) > 0 and n > 0 for k, n in hist.items())
                and sum(int(k) * n for k, n in hist.items()) == model["outcomes"][outcome],
                "Prompt multiplicity does not match model decisions")

    tasks = baseline["tasks"]
    for task, entries in tasks.items():
        require(entries["target"]["rows"] == entries["gt"]["rows"] == sum(entries["gt"]["labels"].values()),
                f"Invalid no-model {task} totals")
    # The intervention and the post-annotation corrections affect disjoint tables.
    # Apply the latter identically to all conditions, including changes in admission.
    d = data["corrections"]["deltas"]
    old_cea = dict(tasks["CEA"]["gt"]["labels"])
    old_cea["Q"] -= d["CEA_Q_absent"] + d["CEA_Q_UNKNOWN"]
    old_cea["NIL"] -= d["CEA_NIL_absent"]
    old_cea["UNKNOWN"] += d["CEA_Q_UNKNOWN"] - d["CEA_UNKNOWN_absent"]
    old_cta = dict(tasks["CTA"]["gt"]["labels"])
    old_cta["Q"] -= d["CTA_Q_UNKNOWN"]
    old_cta["UNKNOWN"] += d["CTA_Q_UNKNOWN"] - d["CTA_UNKNOWN_absent"]
    projections = data["projections"]
    e, t, p = (projections[f"gt/{k}_mammotab_gt.csv"] for k in ("CEA", "CTA", "CPA"))
    require(e["none"]["rows"] == sum(old_cea.values()) and t["none"]["rows"] == sum(old_cta.values())
            and e["veto"]["items_removed"] == data["rule_comparison"]["additional_labels"]["CEA"]
            and e["veto"]["unique_items_lost"] == 0 and t["veto"]["changed"] == 1
            and not e["veto"]["dropped"] and not t["veto"]["dropped"]
            and not p["none"]["changed"] and not p["veto"]["changed"], "Control projections")
    items = counts["item_linked"] + counts["item_unlinked"]
    typed = counts["direct_none"] + counts["direct_below"] + counts["direct_meets"]
    changes = data["rule_comparison"]["additional_labels"]
    gguf_items = items - changes["CEA"]
    gguf_typed = typed - changes["CTA"]
    new_items = gguf_items - old_cea["Q"] - common["confirmed"]
    new_nil = counts["nil"] - old_cea["NIL"]
    more_typed = gguf_typed - old_cta["Q"]
    new_cols = counts["CTA"] - t["none"]["rows"]
    shared, extra = (comp["differences"][k] for k in ("retained", "added"))
    require(shared["CEA"] == shared["aligned_CEA"] == {"changed": common["confirmed"], "UNKNOWN->Q": common["confirmed"]}
            and shared["CTA"] == {"changed": more_typed, "UNKNOWN->Q": more_typed}
            and extra["CEA"] == extra["aligned_CEA"] == {"new_only": new_items + new_nil,
                                                         "absent->Q": new_items, "absent->NIL": new_nil}
            and extra["CTA"] == {"new_only": new_cols, "absent->UNKNOWN": new_cols}
            and new_items >= added["confirmed"] and min(new_nil, more_typed, new_cols) >= 0
            and old_cea["UNKNOWN"] - common["confirmed"] - changes["CEA"] == counts["unknown_linked"] + counts["unknown_unlinked"]
            and old_cta["UNKNOWN"] - more_typed - changes["CTA"] + new_cols == counts["untyped_candidates"] + counts["untyped_empty"]
            and e["none"]["dropped"] == new_items + new_nil
            and e["none"]["items_removed"] == items - old_cea["Q"]
            and t["none"]["changed"] == typed - old_cta["Q"] + new_cols
            and not shared["CPA"] and not extra["CPA"] and tasks["CPA"]["gt"]["rows"] - d["CPA_P_absent"] == counts["CPA"],
            "Task changes do not reconcile with the corrected reference")
    numbers = dict(screen_tables=tables["old"], off_tables=counts["tables"]-tables["added"],
                   off_items=old_cea["Q"], off_cea=e["none"]["rows"],
                   off_typed=old_cta["Q"], off_cta=t["none"]["rows"], added_columns=new_cols,
                   common_confirmed=common["confirmed"], added_confirmed=added["confirmed"],
                   added_existing=new_items - added["confirmed"], added_items=new_items, added_nil=new_nil,
                   added_targets=new_items + new_nil, delta_items=items - old_cea["Q"], delta_typed=typed - old_cta["Q"],
                   gguf_items=gguf_items, gguf_typed=gguf_typed, gguf_delta_items=gguf_items - old_cea["Q"],
                   gguf_delta_typed=more_typed,
                   delta_unique=e["none"]["unique_items_lost"], off_excluded=excluded["tables"],
                   off_rescreened=retained["screened_tables"], off_candidate_tables=retained["llm_tables"],
                   off_linked=retained["unresolved_linked"], off_reviewed=retained["reviewed_link"],
                   off_multiple=retained["multiple_raw"],
                   off_replayed=excluded["replayed"], screened_common=retained["attempts"], screened_reconsidered=excluded["calls"],
                   excluded_requests=rejected["insufficient"], all_insufficient=common["insufficient"] + rejected["insufficient"],
                   confirmed_prompts=sum(prompts["confirmed"].values()),
                   distinct_prompts=sum(sum(hist.values()) for hist in prompts.values()))
    off = 100 * old_cea["Q"] / numbers["off_cea"]
    on = 100 * items / counts["CEA"]
    gguf = 100 * gguf_items / counts["CEA"]
    return {**{k: f"{v:,}" if isinstance(v, int) else v for k, v in numbers.items()},
            "off_coverage": f"{off:.6f}\\%", "on_coverage": f"{on:.6f}\\%", "delta_pp": f"{on - off:.6f}",
            "gguf_coverage": f"{gguf:.6f}\\%", "gguf_delta_pp": f"{gguf - off:.6f}",
            "veto_pp": f"{on - gguf:.6f}"}


def values(data, report, rows):
    q, model, timing = data["quality"], data["gguf_experiment"], data["timing"]
    reference = data["column_evidence_experiment"]
    counts = report["counts"]
    inputs = data["inputs"]
    compressed = [*inputs["enwiki"].values(), inputs["wikidata"]]
    require(len(inputs["enwiki"]) == report["shards"] == 19
            and all(name.startswith("enwiki-2026-11-01-") for name in inputs["enwiki"])
            and inputs["wikidata"]["name"] == "wikidata-20261123-all.json.bz2"
            and all(e["bytes"] > 0 and len(bytes.fromhex(e["sha256"])) == 32
                    for e in (*compressed, inputs["index"])), "Incompatible input records")
    require(all(report[k] == data[k] for k in ("source", "sha256", "bytes"))
            and counts["tables"] == q["kept"] and counts["columns"] == sum(data["columns"].values()),
            "Release, columns or table count differs from replay")
    rejected = sum(q["excluded_after_annotation"].values())
    require(q["input_tables"] == rejected + q["kept"] and q["min_qids_per_body_column"] == 3
            and q["require_one_qualifying_column"] and not q["nil_counts_toward_threshold"]
            and len(q["repaired_tables"]) == 3, "Incomplete or incompatible table selection")
    historical, later = data["title_lists"]
    require(historical["name"] == "enwiki_20261101_title_conflicts.txt"
            and later["name"] == "enwiki_20261101_additional_conflicts.txt"
            and historical["titles"] + later["titles"] == q["title_conflicts"],
            "Title list totals disagree with the release")
    require(data["index_schema"] == 2 and model["policy"] == "column-evidence-v2"
            and model["temperature"] == model["seed"] == 0
            and data["gguf_control"]["llm_model"] == "qwen2.5-0.5b-instruct-q4_k_m.gguf"
            and model["runtime"] == "llama-cpp-python==0.3.38", "Review the model description")
    outcomes, order = model["outcomes"], data["reversed_candidates"]
    require(model["attempts"] == sum(outcomes.values())
            and model["inferences"] == outcomes["confirmed"] + outcomes["veto"] == order["inferences"]
            and model["links"] == outcomes["confirmed"] == len(rows) == order["selected"]
            and order["same"] == order["requests"] == model["attempts_including_rejected"]
            and not any(order[k] for k in ("changed", "different_prompts", "different_proposals")),
            "Inconsistent model decisions")
    positions = {(r["table"], int(r["row"]), int(r["column"])): r for r in rows}
    pairs = {(e["table_id"], e["row"], e["column"]): (e["canonical"], e["alternative"])
             for e in data["cea_equivalences"]}
    require(len(positions) == len(rows) and set(r["group"] for r in rows) == {"A", "B", "C"}
            and len(pairs) == len(data["cea_equivalences"])
            and set(pairs.values()) == {("Q105718143", "Q141872481")}
            and all(r["basis"] in ("direct", "contextual", "alternate")
            and r["assigned"] == r["reviewed"] and r["source"]
            and bool(r["alternative"]) == (r["basis"] == "alternate") for r in rows)
            and pairs == {k: (r["assigned"], r["alternative"]) for k, r in positions.items() if r["alternative"]},
            "Review and equivalence coordinates disagree")
    base = timing["initial_build"]
    control = data["gguf_control"]
    require(timing["selection_start_utc"] < timing["export_start_utc"]
            < timing["concurrent_replay_first_log_utc"] < timing["concurrent_replay_last_log_utc"]
            < timing["export_completed_utc"] and control["selection_start_utc"] < control["order_check_start_utc"]
            < control["order_check_end_utc"] < control["export_completed_utc"],
            "Recorded workloads do not overlap as described")
    def interval(record, start, end):
        return (datetime.fromisoformat(record[end]) - datetime.fromisoformat(record[start])).total_seconds()
    wall = interval(base, "start_utc", "end_utc")
    elapsed = interval(timing, "selection_start_utc", "export_completed_utc")
    export = interval(timing, "export_start_utc", "export_completed_utc")
    comparison = data["rule_comparison"]["elapsed_s"]
    require(base["scope"] == "from_empty" and base["sha256"] == q["input_sha256"]
            and base["tables"] == q["input_tables"] and not base["index_reused"]
            and 0 < base["generation_ns"] <= base["elapsed_ns"]
            and abs(wall - base["elapsed_ns"] / 1e9) < 1
            and abs(elapsed - timing["selection_to_completion_s"]) < .001
            and 0 < export < elapsed and abs(export - timing["export_including_graph_checks_s"]) < .01
            and comparison == timing["archive_comparison_s"] > 0, "Inconsistent timing scopes")
    basis = Counter(r["basis"] for r in rows)
    qids = Counter(r["assigned"] for r in rows)
    require(len({(r["assigned"], r["group"]) for r in rows}) == len(qids),
            "Repeated assignments of a QID span more than one review group")
    numbers = dict(**rule_values(data, report, rows), **correction_values(data, report), checkpoint=q["input_tables"], excluded=rejected, **q["excluded_after_annotation"],
                   historical_titles=historical["titles"], later_titles=later["titles"],
                   conflicts=q["title_conflicts"], **data["columns"], screened=reference["attempts_including_rejected"],
                   retained_requests=reference["attempts"], candidate_tables=reference["candidate_tables"],
                   calls=model["inferences"], confirmed=model["links"], veto=outcomes["veto"],
                   insufficient=reference["outcomes"]["insufficient"], admissions=reference["admissions"],
                   confirmed_tables=len({r["table"] for r in rows}),
                   confirmed_pages=len({r["table"].split("-")[1] for r in rows}),
                   confirmed_qids=len(qids), top_two=sum(n for _, n in qids.most_common(2)),
                   direct_review=basis["direct"], contextual_review=basis["contextual"], aliases=len(pairs))
    return {**comparison_values(data, report), **{k: f"{v:,}" if isinstance(v, int) else v for k, v in numbers.items()},
            "input_gb": f"{sum(e['bytes'] for e in compressed) / 1e9:.2f}",
            "ratio_one": f"{q['kept'] / 980254:.2f}", "ratio_two": f"{q['kept'] / 838930:.2f}",
            "initial_time": duration(base["elapsed_ns"] / 1e9),
            "gguf_time": duration(interval(control, "selection_start_utc", "export_completed_utc")),
            "rules_time": duration(elapsed), "export_time": duration(export), "check_time": duration(comparison)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, help="Local work directory with original run records")
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    data = collect(args.collect) if args.collect else read(HERE / "release.json")
    numbers = values(data, read(HERE / "report.json"), read_tsv(HERE / "review.tsv"))
    if args.collect:
        (HERE / "release.json").write_text(json.dumps(data, indent=2) + "\n", encoding="ascii")
    args.output.write_text("% Generated by anc/release.py.\n" + "".join(
        rf"\expandafter\def\csname mt@{k}\endcsname{{{v}}}" + "\n"
        for k, v in sorted(numbers.items())), encoding="ascii")
