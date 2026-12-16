"""Re-run the recorded requests twice with the local frozen resolver and weights."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_bytes())


def run(snapshot, ledger, fresh=False):
    sys.path.insert(0, str(snapshot / "work/gguf-finale/source"))
    from genera_v2 import (Logged, MODEL, Restauratore, disambiguation, offline, sha, signature)
    sys.addaudithook(offline)
    info = read(ledger / "results/inferenza.json")
    path = ledger / "raw/decisioni.json"
    release = read(HERE / "release.json")
    config = release["gguf_experiment"]
    if not (sha(path) == info["audit_sha256"] == release["selection"]["trace_sha256"]
            and sha(MODEL) == info["model_sha256"] == config["model_sha256"]
            and sha(Path(disambiguation.__file__)) == info["resolver_sha256"] == config["resolver_sha256"]):
        raise ValueError("Mismatched inputs")
    raw = read(path)
    if len(raw) != info["all_attempts_including_rejected"]:
        raise ValueError("Incomplete decision file")

    class Intervention(Logged):
        def _confirm(self, evidence):
            payload = dict(evidence, examples=list(reversed(evidence["examples"])))
            return super()._confirm(payload)

    cases = []
    with Restauratore() as engine:
        if fresh:
            # Use one representative for each distinct original prompt. Start a
            # new inference context for every individual call in both conditions.
            representatives = {}
            for r in raw:
                if r["proposal"]:
                    representatives.setdefault(r["prompt_sha256"], r)
            for key, r in sorted(representatives.items()):
                opts, *fields = r["call"]
                outcomes = []
                for cls in (Logged, Intervention):
                    with cls(MODEL, engine.index, "en", 0) as model:
                        res = model.evaluate(tuple(opts), *fields)
                        if r["proposal"] != res["proposal"]:
                            raise ValueError("Fresh replay proposal mismatch")
                        outcomes.append(res)
                a, b = outcomes
                if a["prompt_sha256"] != key:
                    raise ValueError("Original prompt mismatch")
                cases.append([r["name"], r["row"], r["column"], r["proposal"], key,
                              b["prompt_sha256"], a["outcome"], b["outcome"]])
                if len(cases) % 25 == 0:
                    print(len(cases), "pairs checked", file=sys.stderr, flush=True)
            return cases
        for cls in (Logged, Intervention):
            with cls(MODEL, engine.index, "en", 0) as model:
                for r in raw:
                    opts, *fields = r["call"]
                    result = model.evaluate(tuple(opts), *fields)
                    if signature(r["call"])[0] != r["signature"] or result["proposal"] != r["proposal"]:
                        raise ValueError("Selection changed")
                    if cls is Logged and any(result[k] != r[k] for k in ("outcome", "prompt_sha256", "selected")):
                        raise ValueError(f'Original decision changed at {r["name"]}')
                    if cls is Intervention and r["proposal"]:
                        cases.append([r["name"], r["row"], r["column"], r["proposal"], r["prompt_sha256"],
                                      result["prompt_sha256"], r["outcome"], result["outcome"]])
    return cases


def check(rows, fresh=False):
    if len(rows) != len({tuple(r[:3]) for r in rows}):
        raise ValueError("Duplicate coordinates")
    labels = {"confirmed", "veto"}
    counts = Counter()
    repeated = defaultdict(set)
    for t, i, j, q, before, after, y, z in rows:
        if y not in labels or z not in labels or len(before) != 64 or len(after) != 64:
            raise ValueError("Invalid decision")
        counts["changed_prompt"] += before != after
        counts["same_prompt_changed"] += before == after and y != z
        counts[y + "_to_" + z] += 1
        repeated[after].add(z)
    counts["variable_inputs"] = sum(len(vals) > 1 for vals in repeated.values())
    counts["flips_excluding_variable"] = sum(y != z and len(repeated[h]) == 1 for *_, h, y, z in rows)
    if fresh and len({r[4] for r in rows}) != len(rows):
        raise ValueError("Fresh context ledger has repeated prompts")
    if len(rows) != (167 if fresh else 230) or (not fresh and sum(x[-2] == "confirmed" for x in rows) != 213):
        raise ValueError("Unexpected baseline")
    counts["prompts"] = len({r[4] for r in rows})
    counts["changed_inputs"] = len({r[4] for r in rows if r[4] != r[5]})
    counts["flipped_inputs"] = len({r[4] for r in rows if r[6] != r[7]})
    print(json.dumps(counts, indent=2, sort_keys=True))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--replay", type=Path, help="Prepared local source root")
    p.add_argument("--ledger", type=Path, help="Original work/gguf-finale folder")
    p.add_argument("--output", type=Path, help="Write a new coordinate ledger")
    p.add_argument("--fresh", action="store_true", help="Reload model per unique prompt and condition")
    args = p.parse_args()
    if args.replay and args.ledger and args.output:
        rows = run(args.replay.resolve(), args.ledger.resolve(), args.fresh)
        check(rows, args.fresh)
        with args.output.open("x", encoding="ascii", newline="") as out:
            w = csv.writer(out, delimiter="\t", lineterminator="\n")
            w.writerow("table row column proposal original_prompt reversed_prompt original reversed".split())
            w.writerows(rows)
    elif args.replay or args.ledger or args.output:
        p.error("Supply all three arguments to run local inference")
    else:
        with (HERE / ("fresh.tsv" if args.fresh else "order.tsv")).open(encoding="ascii", newline="") as f:
            rows = list(csv.reader(f, delimiter="\t"))[1:]
        check(rows, args.fresh)
