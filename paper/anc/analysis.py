"""Generate the manuscript's numerical results from a completed SemTab replay."""

import argparse
from collections import Counter
import csv
import json
from pathlib import Path
import re


FILTERS = {
    "cta": ("all", "any", "threshold", "full"),
    "cpa": ("all", "quarter", "half", "half_five", "full"),
}
EVIDENCE_COLUMNS = {
    "cta": ("table", "column", "class", "rows", "direct"),
    "cpa": ("table", "subject", "object", "property", "rows", "eligible", "distinct"),
}
OUTPUT_FILES = {f"{folder}/{task}_mammotab_{folder}.csv"
                for folder in ("gt", "target") for task in ("CEA", "CTA", "CPA")}
OUTPUT_FILES.update(f"{task}_evidence.csv" for task in FILTERS)
LABEL = {"cta": re.compile(r"Q[1-9][0-9]*"), "cpa": re.compile(r"P[1-9][0-9]*")}
REVIEW_COUNTS = ("reviewed_cells", "reviewed_link", "reviewed_unlinked", "reviewed_abstain",
                 "reviewed_cta", "reviewed_cpa", "role_conflict", "review_tables")


def read_json(path):
    def unique(pairs):
        data = dict(pairs)
        if len(data) != len(pairs):
            raise ValueError(f"{path.name}: duplicate JSON key")
        return data

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def check_counts(counts, field):
    for key, n in counts.items():
        if not re.fullmatch(r"[a-zA-Z0-9_]+", key) or type(n) is not int or n < 0:
            raise ValueError(f"Invalid count for {field}.{key}")


def check_digests(report):
    outputs = report["output_sha256"]
    if not OUTPUT_FILES.issubset(outputs):
        raise ValueError("Incomplete output SHA-256 manifest")
    for value in (report["sha256"], report["refinement"]["sha256"], *outputs.values()):
        if not isinstance(value, str) or not re.fullmatch("[0-9a-f]{64}", value):
            raise ValueError("Malformed SHA-256 digest")


def check_distribution(task, groups, report):
    if tuple(groups) != FILTERS[task] or any(not group for group in groups.values()):
        raise ValueError(f"{task}: missing, empty or unexpected filter")
    base = groups["all"]
    for field, counts in groups.items():
        for label, n in counts.items():
            if not LABEL[task].fullmatch(label) or type(n) is not int or not 0 < n <= base[label]:
                raise ValueError(f"{task}: invalid {field} count for {label}")
    for label in base:
        if task == "cta":
            valid = groups["any"][label] >= groups["threshold"][label] >= groups["full"][label]
        else:
            # Full coverage can occur with fewer than five distinct pairs.
            valid = (groups["quarter"][label] >= groups["half"][label]
                     >= max(groups["half_five"][label], groups["full"][label]))
        if not valid:
            raise ValueError(f"{task}: non-nested counts for {label}")
    kind, singular = ("classes", "class") if task == "cta" else ("properties", "property")
    ranking = base.most_common(11)
    if (len(base) != report["distinct_" + kind]
            or sum(v == 1 for v in base.values()) != report[singular + "_singletons"]
            or [list(entry) for entry in ranking[:10]] != report["top_" + kind]
            or len(ranking) > 10 and ranking[9][1] == ranking[10][1]):
        raise ValueError(f"{task}: inconsistent vocabulary or ambiguous top ten")


def evidence(path, report, task):
    from mammotab_replay import digest

    with path.open("rb") as stream:
        if digest(stream) != report["output_sha256"][path.name]:
            raise ValueError(f"{path.name} does not match the replay report")
    with path.open(encoding="utf-8", newline="") as stream:
        rows = csv.reader(stream)
        if next(rows, None) != list(EVIDENCE_COLUMNS[task]):
            raise ValueError(f"{path.name}: unexpected evidence columns")
        yield from rows


def distributions(root, report):
    from mammotab_replay import CPA_EVIDENCE, CTA_EVIDENCE
    from utilities.wikidata_annotations import _cta_threshold

    cta = {key: Counter() for key in FILTERS["cta"]}
    cpa = {key: Counter() for key in FILTERS["cpa"]}
    for _, _, kind, rows, direct in evidence(root / CTA_EVIDENCE, report, "cta"):
        n, d = int(rows), int(direct)
        if n <= 0 or not 0 <= d <= n:
            raise ValueError("Invalid CTA direct count")
        cta["all"][kind] += 1
        if d:
            cta["any"][kind] += 1
        if d / n >= _cta_threshold(n):
            cta["threshold"][kind] += 1
        if d == n:
            cta["full"][kind] += 1
    for _, _, _, kind, rows, eligible, distinct in evidence(root / CPA_EVIDENCE, report, "cpa"):
        n, e, m = int(rows), int(eligible), int(distinct)
        if not 2 <= m <= e <= n:
            raise ValueError("Invalid CPA pair count")
        cpa["all"][kind] += 1
        if 4 * e >= n:
            cpa["quarter"][kind] += 1
        if 2 * e >= n:
            cpa["half"][kind] += 1
            if m >= 5:
                cpa["half_five"][kind] += 1
        if e == n:
            cpa["full"][kind] += 1
    return cta, cpa


def pct(n, total, digits=2):
    if total <= 0 or not 0 <= n <= total:
        raise ValueError(f"Invalid ratio {n}/{total}")
    return f"{100 * n / total:.{digits}f}" + r"\%"


def shifts(task, groups):
    base = groups["all"]
    total = base.total()
    top = [label for label, _ in base.most_common(10)]
    for name, group in groups.items():
        size = group.total()
        distance = sum(abs(group[k] / size - base[k] / total) for k in base) / 2
        yield f"{task}_{name}_row", " & ".join((
            f"{size:,}", pct(size, total), f"{len(group):,}",
            pct(sum(group[k] for k in top), size), f"{distance:.3f}",
        ))


def review_values(report, combined):
    """Partition selected masked predictions by the hidden link, not by the donor rule."""
    refinement = report["refinement"]
    metadata = refinement["corrections"]
    if (not isinstance(metadata, dict) or metadata.get("input_sha256") != refinement["sha256"]
            or metadata.get("cells") != combined["reviewed_cells"]
            or metadata.get("tables") != combined["review_tables"]):
        raise ValueError("Corrections do not match the reviewed input or totals")
    for status in ("reviewed_link", "reviewed_unlinked"):
        if report["assigned_item_statuses"].get(status, 0) != combined[status]:
            raise ValueError(f"Inconsistent item count for {status}")
    values = {key: f"{combined[key]:,}" for key in REVIEW_COUNTS}
    for split, prefix in (("development", "dev"), ("validation", "test")):
        # A zero event count can be absent from a Counter serialized as JSON.
        part = Counter(refinement[split])
        if (part["reviewed_cells"] != part["reviewed_link"] + part["reviewed_unlinked"] + part["reviewed_abstain"]
                or part["review_tables"] > part["tables"]):
            raise ValueError(f"{split}: inconsistent review counts")
        values[prefix + "_reviewed_cells"] = f'{part["reviewed_cells"]:,}'
        if "selected_canonical_match" not in part and "selected_canonical_miss" not in part:
            raise ValueError(f"{split}: missing canonical reference counts")
        for outcome in ("match", "miss"):
            remainder = part["selected_" + outcome] - part["selected_canonical_" + outcome]
            if remainder < 0 or part["selected_other_" + outcome] != remainder:
                raise ValueError(f"{split}: inconsistent canonical reference counts")
    test = Counter(refinement["validation"])
    attempts = test["selected_match"] + test["selected_miss"]
    canonical = test["selected_canonical_match"] + test["selected_canonical_miss"]
    other_match = test["selected_match"] - test["selected_canonical_match"]
    other_miss = test["selected_miss"] - test["selected_canonical_miss"]
    other = other_match + other_miss
    values.update(test_canonical_n=f"{canonical:,}", test_canonical_share=pct(canonical, attempts, 3),
                  test_other_n=f"{other:,}", test_other_match=f"{other_match:,}", test_other_miss=f"{other_miss:,}",
                  test_other_agreement=pct(other_match, other))
    return values


def audit_input(folder, report):
    """Count groups spanning page partitions and compare sorted annotation sets."""
    from contextlib import closing
    import sqlite3

    checks = read_json(folder / "checks.json")
    summary = read_json(folder / "summary.json")
    if checks["sha256"] != report["sha256"] or checks["output_sha256"] != report["output_sha256"]:
        raise ValueError("Audit and replay identify different archives or task streams")
    counts = summary["tables"]
    if sum(counts.values()) != report["counts"]["tables"] or counts.get("error"):
        raise ValueError("Incomplete audit or structural errors")
    db = (folder / "audit.sqlite").resolve().as_uri() + "?mode=ro"
    pages = {}
    with closing(sqlite3.connect(db, uri=True)) as con:
        for name, key in con.execute("SELECT table_id, body_hash FROM duplicates JOIN tables USING(body_hash)"):
            pages.setdefault(key.hex(), []).append(int(name.split("-")[1]) % 5 == 0)
    repeated = sum(map(len, pages.values()))
    if (repeated != summary["duplicates"]["tables"] or len(pages) != summary["duplicates"]["groups"]
            or any(len(group) < 2 for group in pages.values())):
        raise ValueError("Inconsistent duplicate inventory")
    variants = set()
    with (folder / "gruppi.csv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream):
            key = row["gruppo_sha256"]
            outcomes = [int(row["esiti_" + task]) for task in ("cea", "cta", "cpa")]
            if (key in variants or key not in pages or len(pages[key]) != int(row["tabelle"])
                    or min(outcomes) < 1 or not 1 < max(outcomes) <= len(pages[key])):
                raise ValueError("Inconsistent annotation variants")
            variants.add(key)
    if len(variants) != summary["duplicates"]["ambiguous"]:
        raise ValueError("Recheck duplicate groups before reporting label differences")
    return {"sha256": checks["sha256"], "dup_groups": len(pages), "dup_tables": repeated,
            "dup_cross": sum(len(set(group)) == 2 for group in pages.values()), "dup_variant": len(variants),
            "warn_tables": counts.get("warning", 0), "review_only": counts.get("review", 0)}


def refinement_seconds(report, timing):
    elapsed = timing["elapsed_ns"]
    if (type(elapsed) is not int or elapsed <= 0
            or timing["input_sha256"] != report["refinement"]["sha256"]
            or timing["output_sha256"] != report["sha256"]
            or timing["output_bytes"] != report["bytes"]
            or timing["tables"] != report["counts"]["tables"]
            or timing["cells"] != report["counts"]["cells"]):
        raise ValueError("Invalid refinement timing or mismatched archive")
    return f"{elapsed / 1e9:.1f}"


def audit_values(report, audit):
    counts = {k: v for k, v in audit.items() if k != "sha256"}
    check_counts(counts, "audit")
    n = report["counts"]["tables"]
    if (audit["sha256"] != report["sha256"] or counts["warn_tables"] + counts["review_only"] > n
            or not 2 * counts["dup_groups"] <= counts["dup_tables"] <= n
            or max(counts["dup_cross"], counts["dup_variant"]) > counts["dup_groups"]):
        raise ValueError("Inconsistent audit counts")
    return {k: f"{v:,}" for k, v in counts.items()}


def sensitivity_input(verification, report):
    """Retain aggregate mask counts only, omitting cell text and coordinate lists."""
    if (verification["sha256"] != report["sha256"]
            or verification["refinement"] != report["refinement"]
            or verification["measurements"]["validation"] != report["refinement"]["validation"]):
        raise ValueError("Verification and replay disagree")
    return {"sha256": verification["sha256"], "pages": verification["review"]["validation_pages"],
            "masks": [row for row in verification["masks"] if row["split"].startswith("validation")]}


def sensitivity_values(report, sensitivity):
    test = Counter(report["refinement"]["validation"])
    pages = sensitivity["pages"]
    if (sensitivity["sha256"] != report["sha256"] or type(pages) is not int
            or not 0 < pages <= test["review_tables"]):
        raise ValueError("Invalid sensitivity input")
    parts = ("validation", "validation_reviewed_pages", "validation_without_reviewed_pages")
    branches = ("person", "two_canonical")
    kinds = ("canonical", "alias", "redirect", "redirect_title", "section")
    rows = {}
    for row in sensitivity["masks"]:
        part, branch, title = key = row["split"], row["branch"], row["title_kind"]
        counts = {field: row[field] for field in ("predictions", "matches", "misses")}
        check_counts(counts, "masks")
        if (part not in parts or branch not in branches or title not in kinds or key in rows
                or counts["predictions"] != counts["matches"] + counts["misses"]):
            raise ValueError("Invalid or duplicate mask group")
        rows[key] = Counter(counts)
    totals, kept = {}, Counter()
    for title in kinds:
        totals[title] = Counter()
        for branch in branches:
            full, inside, outside = (rows.get((part, branch, title), Counter()) for part in parts)
            if inside + outside != full:
                raise ValueError("Inconsistent page subsets")
            totals[title].update(full)
            kept.update(outside)
    for branch in branches:
        for name, suffix in (("matches", "_match"), ("misses", "_miss")):
            n = sum(row[name] for (part, b, _), row in rows.items() if part == parts[0] and b == branch)
            if n != test[branch + suffix]:
                raise ValueError("Mask branch disagrees with replay")
    for name, suffix in (("matches", "_match"), ("misses", "_miss")):
        if totals["canonical"][name] != test["selected_canonical" + suffix]:
            raise ValueError("Canonical masks disagree with replay")
    values = {"sens_pages": f"{pages:,}", "sens_attempts": f'{kept["predictions"]:,}',
              "sens_miss": f'{kept["misses"]:,}', "sens_agreement": pct(kept["matches"], kept["predictions"], 5)}
    totals["redirect"].update(totals["redirect_title"])
    for kind in ("alias", "redirect", "section"):
        values[kind + "_n"] = f'{totals[kind]["predictions"]:,}'
        values[kind + "_match"] = f'{totals[kind]["matches"]:,}'
    return values


def refinement_values(report, siblings):
    refinement = report["refinement"]
    dev, test = refinement["development"], refinement["validation"]
    combined = Counter(dev)
    combined.update(test)
    if (combined["tables"] != report["counts"]["tables"]
            or combined["selected_fills"] != report["assigned_item_statuses"]["column_repeat"]
            or siblings["source"] != report["source"] or siblings["held_out_tables"] != test["tables"]
            or siblings["recipients"] != test["selected_fills"]
            or siblings["recipient_tables"] != test["tables_with_fills"]
            or not 0 < siblings["recipient_pages"] <= siblings["held_out_pages"] <= siblings["held_out_tables"]
            or siblings["recipient_pages"] > siblings["recipient_tables"]):
        raise ValueError("Inconsistent refinement inputs")
    values = {key: f"{combined[key]:,}" for key in
              ("phase", "residence", "production_country", "selected_fills", "tables_with_fills",
               "tables_changed", "person_fills", "two_canonical_fills")}
    if "corrections" in refinement:
        values.update(review_values(report, combined))
    reasons = ("residence", "production_country", "reviewed_cpa", "role_conflict")
    values["removed_cpa"] = f"{sum(combined[key] for key in reasons):,}"
    values["fills_pct"] = pct(combined["selected_fills"], combined["selected_fills"]
                              + report["counts"]["unknown_unlinked"])
    for prefix, part in (("dev", dev), ("test", test)):
        check_counts(part, prefix)
        if (part["repeated"] > part["direct"]
                or not part["tables_with_fills"] <= part["tables_changed"] <= part["tables"]
                or part["tables_with_fills"] > part["selected_fills"]):
            raise ValueError(f"{prefix} inconsistent table or reference counts")
        for suffix in ("match", "miss", "fills"):
            if part["selected_" + suffix] != part["person_" + suffix] + part["two_canonical_" + suffix]:
                raise ValueError("Overlapping or missing transfer decisions")
            # A role veto can remove the selected decision while retaining
            # both exploratory rules, so their intersection need not equal two_canonical.
            if (not part["selected_" + suffix] <= part["canonical_" + suffix] <= part["unanimous_" + suffix]
                    or not part["two_canonical_" + suffix] <= part["two_runs_" + suffix] <= part["unanimous_" + suffix]):
                raise ValueError(f"{prefix} inconsistent transfer rules for {suffix}")
        for key in ("tables", "direct", "repeated", "selected_fills", "selected_match", "selected_miss",
                    "phase", "residence", "production_country"):
            values[prefix + "_" + key] = f"{part[key]:,}"
        for rule in ("unanimous", "canonical", "two_runs", "two_canonical", "person", "selected"):
            hits, misses = part[rule + "_match"], part[rule + "_miss"]
            attempts = hits + misses
            if not 0 < attempts <= part["repeated"]:
                raise ValueError(f"{prefix} inconsistent prediction count for {rule}")
            agreement = pct(hits, attempts, 3)
            values[prefix + "_" + rule + "_row"] = " & ".join((
                f"{attempts:,}", f"{misses:,}", agreement, f'{part[rule + "_fills"]:,}',
            ))
            if rule == "selected":
                values[prefix + "_attempts"] = f"{attempts:,}"
                values[prefix + "_agreement"] = agreement
                values[prefix + "_covered"] = pct(attempts, part["repeated"])
                values[prefix + "_abstain"] = f'{part["repeated"] - attempts:,}'
                values[prefix + "_all"] = pct(attempts, part["direct"])
    for variant in ("same_header", "text_only"):
        counts = siblings[variant]
        check_counts(counts, variant)
        if (counts["total"] != test["selected_fills"]
                or counts["eligible"] + counts["no_usable_header"] != counts["total"]
                or counts["witnessed"] + counts["no_witness"] != counts["eligible"]
                or counts["witnessed"] > siblings["text_only"]["witnessed"]
                or variant == "text_only" and counts["no_usable_header"] != 0
                or sum(counts[k] for k in ("all_agree", "mixed", "all_disagree")) != counts["witnessed"]):
            raise ValueError("Invalid sibling diagnostic")
        for key, n in counts.items():
            values[variant + "_" + key] = f"{n:,}"
        values[variant + "_coverage"] = pct(counts["witnessed"], counts["total"])
        values[variant + "_agreement"] = pct(counts["all_agree"], counts["witnessed"])
    return values


def manuscript_values(report, cta, cpa):
    check_digests(report)
    check_distribution("cta", cta, report)
    check_distribution("cpa", cpa, report)
    c = report["counts"]
    check_counts(c, "counts")
    check_counts(report["assigned_item_statuses"], "assigned_item_statuses")
    items = c["item_linked"] + c["item_unlinked"]
    unknown = c["unknown_linked"] + c["unknown_unlinked"]
    typed = cta["all"].total()
    untyped = c["untyped_candidates"] + c["untyped_empty"]
    if not (c["CEA"] == items + c["nil"] + unknown <= c["cells"]
            and items == sum(report["assigned_item_statuses"].values())
            and 0 < report["distinct_items"] <= items
            and c["columns"] == c["CTA"] == typed + untyped
            and typed == c["direct_meets"] + c["direct_below"] + c["direct_none"]
            and cta["any"].total() == typed - c["direct_none"]
            and cta["threshold"].total() == c["direct_meets"] and cpa["all"].total() == c["CPA"]
            and c["threshold_with_copies_only"] <= min(c["direct_meets"], c["copied_direct"])
            and cpa["quarter"].total() == c["CPA"] - c["under_quarter"]
            and cpa["half"].total() == c["CPA"] - c["under_half"] and c["under_two_pairs"] == 0
            and cpa["full"].total() == c["full_rows"]
            and c["under_half_two_pairs"] <= min(c["two_pairs"], c["under_half"])
            and c["same_property"] <= c["bidirectional"] <= c["CPA"] // 2
            and c["identical_json"] == c["tables"]):
        raise ValueError("Inconsistent counts or unsupported archive. Review the manuscript before rebuilding.")
    counts = {
        **c, "items": items, "unknown": unknown, "typed": typed, "untyped": untyped,
        "distinct_items": report["distinct_items"], "classes": len(cta["all"]), "properties": len(cpa["all"]),
        "single_classes": report["class_singletons"], "single_properties": report["property_singletons"],
        "targets": c["CEA"] + c["CTA"] + c["CPA"], "untargeted": c["cells"] - c["CEA"],
        "redirects": report["assigned_item_statuses"]["redirect"],
        "unordered": c["CPA"] - c["bidirectional"], "different": c["bidirectional"] - c["same_property"],
        "lost_classes": len(cta["all"]) - len(cta["threshold"]),
        "cpa_half_vocabulary": len(cpa["half"]),
        "lost_properties": len(cpa["all"]) - len(cpa["half"]),
        "direct_short": typed - c["direct_meets"],
    }
    data = {key: f"{value:,}" for key, value in counts.items()}
    for key, total in (("items", c["CEA"]), ("nil", c["CEA"]), ("unknown", c["CEA"]),
                       ("CEA", c["cells"]), ("typed", c["CTA"]), ("unknown_unlinked", unknown),
                       ("unknown_linked", unknown), ("direct_short", typed), ("direct_none", typed),
                       ("tables_with_cpa", c["tables"]), ("under_half", c["CPA"]), ("under_quarter", c["CPA"]),
                       ("two_pairs", c["CPA"]), ("repeated_pairs", c["CPA"]), ("different", c["bidirectional"])):
        data[key + "_pct"] = pct(counts[key], total)
    for task, groups in (("cta", cta), ("cpa", cpa)):
        data.update(shifts(task, groups))
    for label, groups, rule in (("Q5", cta, "threshold"), ("P175", cpa, "full"), ("P54", cpa, "full")):
        n, retained = groups["all"][label], groups[rule][label]
        data[label] = f"{n:,}"
        data[label + "_kept"] = f"{retained:,}"
        data[label + "_pct"] = pct(retained, n)
    for label, total in cpa["all"].most_common(10):
        data[label + "_total"] = f"{total:,}"
        for rule in ("half", "full"):
            data[label + "_" + rule] = f"{100 * cpa[rule][label] / total:.1f}"
    data["hash"] = report["sha256"]
    data["bytes"] = f'{report["bytes"]:,}'
    return data


def write_counts(path, groups):
    with path.open("w", encoding="ascii", newline="") as stream:
        writer = csv.writer(stream, delimiter="\t", lineterminator="\n")
        writer.writerow(["label", *groups])
        for label in sorted(groups["all"]):
            writer.writerow([label, *(counts[label] for counts in groups.values())])


def load_counts(path):
    with path.open(encoding="ascii", newline="") as stream:
        rows = csv.reader(stream, delimiter="\t")
        header = next(rows, None)
        task = next((name for name, fields in FILTERS.items() if header == ["label", *fields]), None)
        if not task or path.stem in FILTERS and task != path.stem:
            raise ValueError(f"{path.name}: unexpected columns")
        groups = {name: Counter() for name in FILTERS[task]}
        for line, row in enumerate(rows, 2):
            if (len(row) != len(header) or not LABEL[task].fullmatch(row[0])
                    or not all(v.isdecimal() for v in row[1:]) or int(row[1]) == 0):
                raise ValueError(f"{path.name}:{line}: invalid identifier or counts")
            label, *values = row
            if label in groups["all"]:
                raise ValueError(f"{path.name}:{line}: duplicate identifier {label}")
            for counts, value in zip(groups.values(), values, strict=True):
                if number := int(value):
                    counts[label] = number
    return groups


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", type=Path, help="Recompute aggregate files from a MammoTab replay directory")
    parser.add_argument("--siblings", type=Path, help="Recompute with the sibling-table diagnostic JSON")
    parser.add_argument("--audit", type=Path, help="Full audit folder with duplicate comparison")
    parser.add_argument("--verification", type=Path, help="Independent verification JSON for corrected data")
    parser.add_argument("--output", type=Path, default=Path("results.tex"))
    args = parser.parse_args()
    folder = Path(__file__).parent
    if args.replay:
        if not args.siblings:
            parser.error("--replay requires --siblings")
        report = read_json(args.replay / "report.json")
        siblings = read_json(args.siblings)
        cta, cpa = distributions(args.replay, report)
    else:
        if args.siblings or args.verification or args.audit:
            parser.error("--siblings, --verification and --audit require --replay")
        report = read_json(folder / "report.json")
        siblings = read_json(folder / "siblings.json")
        cta, cpa = load_counts(folder / "cta.tsv"), load_counts(folder / "cpa.tsv")
    values = manuscript_values(report, cta, cpa)
    values.update(refinement_values(report, siblings))
    if "corrections" in report["refinement"]:
        extra = folder / "sensitivity.json"
        if args.replay and not (args.verification and args.audit):
            parser.error("Corrected archives require --verification and --audit with --replay")
        subset = sensitivity_input(read_json(args.verification), report) if args.replay else read_json(extra)
        values.update(sensitivity_values(report, subset))
        audit_file = folder / "audit.json"
        audit = audit_input(args.audit, report) if args.replay else read_json(audit_file)
        values.update(audit_values(report, audit))
        timing_file = folder / "timing.json"
        if timing_file.exists():
            values["refinement_seconds"] = refinement_seconds(report, read_json(timing_file))
        if args.replay:
            audit_file.write_text(json.dumps(audit, sort_keys=True, indent=2) + "\n", encoding="ascii")
            extra.write_text(json.dumps(subset, sort_keys=True, indent=2) + "\n", encoding="ascii")
    if args.replay:
        (folder / "siblings.json").write_bytes(args.siblings.read_bytes())
        for task, groups in (("cta", cta), ("cpa", cpa)):
            write_counts(folder / f"{task}.tsv", groups)
        (folder / "report.json").write_bytes((args.replay / "report.json").read_bytes())
    lines = ["% Generated from aggregate counts by analysis.py."]
    lines += [rf"\expandafter\def\csname mt@{key}\endcsname{{{val}}}" for key, val in sorted(values.items())]
    args.output.write_text("\n".join(lines) + "\n", encoding="ascii")
