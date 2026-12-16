"""Reconcile the additional experiments and generate the corresponding TeX numbers."""
import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import subprocess
import sys

HERE = Path(__file__).resolve().parent


def read(name):
    return json.loads((HERE / (name + ".json")).read_bytes())


def rows(name):
    with (HERE / (name + ".tsv")).open(encoding="utf-8", newline="") as stream:
        return list(csv.DictReader(stream, delimiter="\t"))


def compute(name, *args):
    return json.loads(subprocess.check_output([sys.executable, "-IB", str(HERE / (name + ".py")), *args]))


def require(condition, label):
    if not condition:
        raise ValueError(f"Experiment mismatch: {label}")


def percent(x, n):
    return f"{100*x/n:.2f}\\%"


def compute_controls(release):
    d = release["corrections"]["deltas"]
    baseline = release["comparison"]["baseline"]["tasks"]
    return dict(off_items=baseline["CEA"]["gt"]["labels"]["Q"] - d["CEA_Q_absent"] - d["CEA_Q_UNKNOWN"],
                off_typed=baseline["CTA"]["gt"]["labels"]["Q"] - d["CTA_Q_UNKNOWN"])


def values():
    report, release, t, siblings = map(read, ("report", "release", "transfers", "siblings"))
    valid = report["refinement"]["validation"]
    require(t["sha256"]["archive"] == report["sha256"] == release["sha256"], "archive")
    require(t["sha256"]["index"] == release["inputs"]["index"]["sha256"], "index")
    require(t["validation_pages"] == siblings["held_out_pages"] and
            all(valid[k] == v for k, v in t["validation_counts"].items() if k in valid), "masking")
    display = t["display_total"]
    extra = t["display_by_rule"]["rule_abstains"]
    predicted = t["display_by_rule"]["rule_predicts"]
    require(not any(t["different_display_prediction"].values()) and
            Counter(display) == Counter(extra) + Counter(predicted) and
            sum(display.values()) == valid["repeated"] and
            predicted["match"] == valid["person_match"] + valid["two_canonical_match"] and
            predicted["miss"] == valid["person_miss"] + valid["two_canonical_miss"], "lookup")
    answered = display["match"] + display["miss"]
    more = extra["match"] + extra["miss"]
    v = dict(display_n=answered, display_match=display["match"], display_miss=display["miss"],
             display_agreement=percent(display["match"], answered),
             display_coverage=percent(answered, valid["repeated"]),
             display_extra=more, display_extra_match=extra["match"], display_extra_miss=extra["miss"],
             display_extra_agreement=percent(extra["match"], more))
    pieces = t["witness_decomposition"]
    by_page = t["after_removing_canonical_by_page"]
    totals = sum((Counter(pieces[k]) for k in ("both", "canonical_only", "other_only")), Counter())
    remainder = pieces["after_removing_canonical"]
    require(all(totals[k] == siblings["same_header"][k] for k in ("all_agree", "all_disagree", "mixed"))
            and set(pieces["canonical_only"]) == {"all_agree"}
            and set(remainder) == {"all_agree", "all_disagree"}
            and sum((Counter(c) for c in by_page.values()), Counter()) == remainder
            and sum(remainder.values()) + pieces["canonical_only"]["all_agree"] == totals.total(),
            "counterparts")
    v.update(canonical_only=pieces["canonical_only"]["all_agree"], both_kinds=sum(pieces["both"].values()),
             other_only=sum(pieces["other_only"].values()), other_witnesses=sum(remainder.values()),
             other_share=percent(sum(remainder.values()), siblings["recipients"]), other_pages=len(by_page),
             other_agree=remainder["all_agree"], other_disagree=remainder["all_disagree"],
             other_cluster=by_page["146895"]["all_disagree"])
    residual = t["residual_witnesses"]
    kinds = residual["by_kind"]
    witnesses = residual["witnesses_by_page"]
    require(not residual["overlapping_recipients"] and not kinds["section"]["recipients"]
            and kinds["redirect"]["all_agree"] == kinds["redirect"]["recipients"] == remainder["all_agree"]
            and kinds["different_title"]["all_disagree"] == kinds["different_title"]["recipients"] == remainder["all_disagree"]
            and witnesses.keys() == by_page.keys(), "counterpart types")
    records = [dict(zip(residual["witness_fields"], row, strict=True))
               for page in witnesses.values() for row in page]
    for kind, counts in kinds.items():
        occurrences = [x for x in records if x["kind"] == kind]
        require(len({(x["table"], x["body_row"], x["column"]) for x in occurrences}) == counts["distinct_witness_cells"]
                and sum(x["recipients"] for x in occurrences) == counts["witness_pairs"]
                and all((x["transferred"] == x["witness_item"]) == (kind == "redirect")
                        for x in occurrences), "witness coordinates")
    strike = [x for x in records if x["table"].split("-")[1] == "146895"]
    us = [x for x in strike if x["transferred"] == "Q30" and x["witness_item"] == "Q11220"]
    uk = [x for x in strike if x["transferred"] == "Q145" and x["witness_item"] == "Q174193"]
    require(len(strike) == 4 and len(us) == 1 and len(uk) == 3
            and all(x["heading"] == "Country" for x in strike)
            and (us[0]["table"], us[0]["body_row"], us[0]["column"]) == ("enwiki-146895-6", 8, 3)
            and all(x["recipients"] + us[0]["recipients"] == v["other_cluster"] for x in uk),
            "List of strikes")
    v.update(witness_cells=sum(k["distinct_witness_cells"] for k in kinds.values()),
             strike_us=us[0]["recipients"], strike_uk=uk[0]["recipients"])
    sample = read("sample")
    groups = [sample[k] for k in ("multiple_with", "person_with", "multiple_without", "person_without")]
    require(sample["archive_sha256"] == report["sha256"] and
            sum(c["cells"] for c in groups) == siblings["recipients"] and
            sum(c["cells"] for c in groups[:2]) == siblings["same_header"]["witnessed"] and
            sum(c["sampled"] for c in groups) == sample["cases"]
            and max(c["sampled"] for c in groups) <= sample["unique_sampled_pages"] <= sample["cases"]
            and all(c["sampled"] == 50 <= c["pages"] for c in groups), "sample")
    v["sample_cases"] = sample["cases"]
    v["sample_pages"] = sample["unique_sampled_pages"]
    p, o, r = map(compute, ("proposals", "order", "residual"))
    ab = p["rules_release"]
    overlap = p["development_overlap"]
    require(ab["tables"] == report["counts"]["tables"] and ab["cea_targets"] == report["counts"]["CEA"]
            and ab["cpa"] == report["counts"]["CPA"] and p["additional_cta"] == [["enwiki-37874848-2",3,"Q5"]]
            and p["requests"] == release["gguf_experiment"]["attempts_including_rejected"]
            and overlap["either"][2] == 0, "fixed proposals")
    ctx = compute("context")
    rules = release["rule_selection"]
    require(ctx["tables"] == p["replayed_tables"] and ctx["requests"] == p["requests"] and
            ctx["selected"] == p["proposals"] == report["assigned_item_statuses"]["column_evidence"] and
            ctx["tables_selected"] == rules["tables"] and ctx["unique_items"] == rules["distinct_items"]
            and ctx["pages_selected"] == rules["pages"] and
            all(Counter(ctx["variants"][mode]) == Counter(same_item=ctx["selected"],
                both_abstain=ctx["requests"]-ctx["selected"])
                for mode in ("reversed_candidates", "reversed_examples", "reversed_both")),
            "deterministic proposals")
    base = release["projections"]
    expected = compute_controls(release)
    delta = ctx["impacts"]["none"]
    require(ab["items"] + delta["CEA_assigned"] == expected["off_items"]
            and ab["typed_columns"] + delta["CTA_assigned"] == expected["off_typed"]
            and report["counts"]["CTA"] + delta["CTA_targets"] == base["gt/CTA_mammotab_gt.csv"]["none"]["rows"]
            and ab["cea_targets"] + delta["CEA_targets"] == base["gt/CEA_mammotab_gt.csv"]["none"]["rows"]
            and -delta["tables"] == release["column_evidence_experiment"]["admissions"],
            "no-proposal replay")
    v.update(context_large=ctx["more_than_four"], context_different=ctx["different_set"],
             rule_top_two=ctx["top_two"])
    selected = [row for row in rows("context") if row["selected"]]
    leaders = Counter(row["selected"] for row in selected).most_common(2)
    require([key for key, _ in leaders] == ["Q513702", "Q219127"], "most frequent rule assignments")
    for mode in ("last", "no_examples", "no_heading_caption"):
        tally = Counter(ctx["variants"][mode])
        effects = Counter(ctx["impacts"][mode])
        require(tally["switched"] == 0 and tally.total() == ctx["requests"]
                and tally["same_item"] + tally["lost"] == ctx["selected"],
                "context perturbations")
        for field in ("lost", "gained", "same_item"):
            v[f"{mode}_{field}"] = tally[field]
        lost = [x for x in selected if not x[mode]]
        require(len(lost) == tally["lost"], "losses by referent")
        if mode == "no_heading_caption":
            v["heading_category"] = sum(x["selected"] == "Q219127" for x in lost)
        if mode == "no_examples":
            v["examples_novikov"] = sum(x["selected"] == "Q513702" for x in lost)
        v[mode + "_answers"] = tally["same_item"] + tally["gained"]
        for field in ("CEA_assigned", "CTA_assigned", "tables"):
            v[f"{mode}_{field}"] = f"\\({effects[field]:,}\\)"
    require(ctx["impacts"]["no_examples"]["tables"] == delta["tables"]
            and ctx["impacts"]["last"]["tables"] == ctx["impacts"]["no_heading_caption"]["tables"] == 0,
            "admissions under context changes")
    v.update(proposal_tables=p["replayed_tables"],
             veto_prompts=p["unique_prompts"]["veto"], veto_novikov=p["veto_by_item"]["Q513702"],
             veto_carr=p["veto_by_item"]["Q107615998"], veto_collins=p["veto_by_item"]["Q21191671"],
             veto_direct=p["veto_evidence"]["direct"], pilot_requests=overlap["pilot"][0],
             graph_requests=overlap["graph"][0])
    for key in ("pilot", "graph", "both", "either"):
        v[key + "_accepted"] = overlap[key][1]
    coordinates = {(x["table"], x["row"], x["column"]): (x[k], label)
                   for name, k, label in (("review", "assigned", "confirmed"), ("veto", "proposal", "veto"))
                   for x in rows(name)}
    calls = rows("order")
    groups = sorted({x["original_prompt"] for x in calls})
    require([[x["table"], int(x["row"]), int(x["column"]), x["proposal"], x["original"],
              groups.index(x["original_prompt"])] for x in calls] == read("proposals")["proposals"],
            "prompt groups or original order")
    require(len(calls) == len(coordinates) == p["proposals"] and
            {(x["table"], x["row"], x["column"]): (x["proposal"], x["original"]) for x in calls} == coordinates
            and o["same_prompt_changed"] == 0 and o["prompts"] == sum(p["unique_prompts"].values()),
            "inference ledger")
    flips = [x for x in calls if x["original"] != x["reversed"]]
    cold = compute("order", "--fresh")
    original = {x["original_prompt"]: (x["original"], x["reversed_prompt"]) for x in calls}
    pairs = rows("fresh")
    keys = ("table", "row", "column", "proposal", "original_prompt", "reversed_prompt")
    inputs = {tuple(x[k] for k in keys) for x in calls}
    require(all(tuple(x[k] for k in keys) in inputs for x in pairs), "paired coordinates")
    require({x["original_prompt"]: x["reversed_prompt"] for x in pairs} ==
            {k: v[1] for k, v in original.items()}, "fresh context inputs")
    variable = [x for x in calls if x["table"] == "enwiki-23385853-2" and x["column"] == "4"]
    require(o["variable_inputs"] == 1 and len({x["reversed_prompt"] for x in variable}) == 1
            and Counter(x["reversed"] for x in variable) == {"confirmed": 1, "veto": 3}
            and cold["same_prompt_changed"] == 0
            and {x["proposal"] for x in pairs if x["original"] != x["reversed"]} == {"Q513702"},
            "order sensitivity examples")
    v.update(fresh_changes=cold["flipped_inputs"], fresh_lost=cold["confirmed_to_veto"],
             fresh_gained=cold["veto_to_confirmed"], order_stable_flips=o["flips_excluding_variable"],
             fresh_original_diff=sum(original[x["original_prompt"]][0] != x["original"] for x in pairs))
    v.update(order_changed=o["changed_prompt"], order_inputs=o["changed_inputs"], order_flips=len(flips),
             order_flipped_inputs=o["flipped_inputs"], order_lost=o["confirmed_to_veto"], order_gained=o["veto_to_confirmed"],
             order_novikov=sum(x["proposal"] == "Q513702" for x in flips))
    flags = [x for x in rows("residual") if x["category"] != "country_topic"]
    a, b = r["cta_phase_season"], r["cpa_total"]
    v.update(role_flags=len(flags), role_tables=len({x["table"] for x in flags}),
             role_pages=len({x["table"].split("-")[1] for x in flags}),
             phase_flags=a["assignments"], phase_full=a["full"], phase_one=a["full_single_item"],
             prop_flags=b["assignments"], prop_half=b["half"], prop_full=b["full"],
             prop_full_votes=b["full_unanimous"], topic_count=r["country_topic"]["assignments"])
    require(a["assignments"] == a["threshold"] and
            r["country_topic"]["below_two_without_topic"] == v["topic_count"], "role counts")
    for group, key in (("cpa_capital_role", "capital"), ("cpa_citizenship_role", "citizen"), ("cpa_match_venue", "venue")):
        v["flag_" + key + "_row"] = " & ".join(f"{r[group][k]:,}" for k in ("assignments", "half", "full", "full_unanimous"))
    # Remove *all* four groups from both sides of the comparison. A label
    # surviving this worst-case removal cannot be lost by removing a subset.
    for task, rule in (("cta", "threshold"), ("cpa", "half")):
        flagged = [x for x in flags if x["category"].startswith(task)]
        cuts = Counter(x["label"] for x in flagged)
        kept = Counter(x["label"] for x in flagged if task == "cta" or 2*int(x["covered"]) >= int(x["rows"]))
        base = {x["label"]: x for x in rows(task)}
        require(all(int(base[k]["all"]) > n and int(base[k][rule]) > kept[k] for k,n in cuts.items()),
                "flag removal changes vocabulary")
    return {k: f"{x:,}" if isinstance(x, int) else x for k,x in v.items()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    args.output.write_text("% Generated by anc/experiments.py.\n" + "".join(
        rf"\expandafter\def\csname mt@{k}\endcsname{{{v}}}" + "\n"
        for k, v in sorted(values().items())), encoding="ascii")
