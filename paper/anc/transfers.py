"""Recompute the display-title baseline and cross-table controls on validation pages.

Python 3.10+ and the standard library only. Run from the supplement with
python transfers.py FINAL.zip WIKIDATA.sqlite > fresh.json
and compare fresh.json with transfers.json. Both inputs are read-only.
The index must be the frozen enwiki SQLite snapshot identified in release.json.
"""

import argparse
from collections import Counter, defaultdict
from contextlib import closing
from functools import lru_cache
from hashlib import sha256
from html import unescape
from html.entities import html5
import json
from pathlib import Path
import re
import sqlite3
from unicodedata import normalize
from urllib.parse import unquote
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
TABLE = re.compile(r"json/enwiki-([0-9]+)-[0-9]+\.json")
QID = re.compile(r"Q[0-9]{1,18}")
ESC = re.compile(r"&(?:#[0-9]{1,10}|#[xX][0-9A-Fa-f]{1,8}|[a-zA-Z][a-zA-Z0-9]*);")
DIRECT = {"title", "redirect", "redirect_title"}
STOP = {"none", "n/a", "unknown", "yes", "no", "other", "others", "various", "tba",
        "tbd", "total", "all", "vacant", "unavailable", "not applicable", "missing"}
BLOCK = {"place of birth", "birthplace", "country of birth", "nationality", "place of death",
         "city", "town", "town/city", "location", "county", "province", "district", "country",
         "chassis", "make", "production country", "headquarters", "venue", "stadium", "constructor",
         "manufacturer"}


def clean(value):
    return normalize("NFC", " ".join(value.split()))


def title(value):
    value = clean(value.replace("_", " "))
    return value[:1].upper() + value[1:]


def witness_kind(status, link, label):
    """Classify redirects first, then fragments on direct links, then titles."""
    if status in {"redirect", "redirect_title"}:
        return "redirect"
    if status != "title":
        raise ValueError(f"Unresolved link status: {status}")
    raw = unquote(link)
    if "&" in raw:
        raw = ESC.sub(lambda m: unescape(m[0]) if m[0][1] == "#" else html5.get(m[0][1:], m[0]), raw)
    key, _, fragment = raw.partition("#")
    if clean(fragment.replace("_", " ")):
        return "section"
    return "canonical" if title(key.strip().lstrip(":")) == label else "different_title"


def canonical(status, link, label):
    return status == "title" and witness_kind(status, link, label) == "canonical"


def display_lookup(db):
    @lru_cache(maxsize=250_000)
    def lookup(label):
        # The input is literal display text, never a decoded hyperlink.
        hits = db.execute("SELECT item FROM titles WHERE wiki='enwiki' AND title=? LIMIT 2",
                          (title(label),)).fetchall()
        if len(hits) == 1:
            return f"Q{hits[0][0]}"
        return "multiple" if hits else "absent"
    return lookup


def mask(table, lookup, counts, paired):
    """For each linked run, remove all of its evidence, including conflicting votes."""
    h = len(table["header"])
    text, links, items, methods, types = (table[k][h:] for k in ("text", "link", "entity", "link_status", "types"))
    for j, column in enumerate(zip(*links)):
        if not any(column):
            continue
        direct = {i for i, link in enumerate(column)
                  if link and methods[i][j] in DIRECT and QID.fullmatch(items[i][j])}
        counts["direct"] += len(direct)
        if not direct:
            continue
        blocked = h and clean(table["header"][-1][j]).casefold() in BLOCK
        # A run can include unlinked copies. Only its linked rows supply evidence.
        grouped = {}
        last = None
        for i, row in enumerate(text):
            label = clean(row[j])
            if label != last:
                start = i
                last = label
            if column[i] and len(label) >= 3:
                grouped.setdefault(label, {}).setdefault(start, []).append(i)
        for label, runs in grouped.items():
            if len(runs) < 2 or label.casefold() in STOP or not any(map(str.isalpha, label)):
                continue
            rows = [i for run in runs.values() for i in run]
            if direct.isdisjoint(rows):
                continue
            baseline = lookup(label)
            votes = Counter(items[i][j] if i in direct else None for i in rows)
            nonexact = {i for i in rows if not canonical(methods[i][j], column[i], label)}
            nonhuman = {i for i in rows if "Q5" not in types[i][j]}
            for run in runs.values():
                hidden = [items[i][j] if i in direct else None for i in run]
                for item in hidden:
                    votes[item] -= 1
                    if votes[item] == 0:
                        del votes[item]
                human = not nonhuman or nonhuman.issubset(run)
                selected = (len(votes) == 1 and None not in votes and nonexact.issubset(run)
                            and not (blocked and human)
                            and (len(runs) >= 3 or (human and " " in label)))
                for i in run:
                    if i not in direct:
                        continue
                    counts["repeated"] += 1
                    item = items[i][j]
                    outcome = "match" if baseline == item else ("miss" if baseline.startswith("Q") else baseline)
                    arm = "rule_predicts" if selected else "rule_abstains"
                    paired[arm][outcome] += 1
                    if selected:
                        prediction = next(iter(votes))
                        result = "match" if prediction == item else "miss"
                        counts["selected_" + result] += 1
                        counts[("person_" if len(runs) == 2 else "two_canonical_") + result] += 1
                        if i not in nonexact:
                            counts["selected_canonical_" + result] += 1
                        if prediction != baseline:
                            counts["rule_differs_from_display"] += 1
                votes.update(hidden)


def agreement(item, items):
    if not items:
        return "no_witness"
    if item not in items:
        return "all_disagree"
    return "all_agree" if len(items) == 1 else "mixed"


def sibling_check(page, tables, names, targets, summary, groups, other_pages, residual):
    """One vote per recipient cell, irrespective of how many other tables supply evidence."""
    needed = {(label, heading) for _, label, heading, _ in targets if heading}
    sources = defaultdict(set)
    alternatives = defaultdict(list)
    if len(tables) > 1:
        for origin, table in enumerate(tables):
            header = table["header"]
            if not header:
                continue
            headings = list(map(clean, header[-1]))
            for i in range(len(header), len(table["link_status"])):
                for j, method in enumerate(table["link_status"][i]):
                    if method not in DIRECT:
                        continue
                    label = clean(table["text"][i][j])
                    key = label, headings[j]
                    if key not in needed:
                        continue
                    item, link = table["entity"][i][j], table["link"][i][j]
                    if link and QID.fullmatch(item):
                        kind = witness_kind(method, link, label)
                        sources[key].add((origin, item, kind == "canonical"))
                        if kind != "canonical":
                            alternatives[key].append((origin, kind, i-len(header), j, item, link))
    for (origin, label, heading, item), count in targets.items():
        if not heading:
            summary["no_usable_header"] += count
            continue
        exact, other = set(), set()
        for source, qid, same in sources[label, heading]:
            if source != origin:
                (exact if same else other).add(qid)
        outcome = agreement(item, exact | other)
        summary[outcome] += count
        if exact or other:
            arm = "both" if exact and other else "canonical_only" if exact else "other_only"
            groups[arm][outcome] += count
        if other:
            reduced = agreement(item, other)
            groups["after_removing_canonical"][reduced] += count
            other_pages[str(page)][reduced] += count
            witnesses = [(kind, names[src], i, j, qid, link)
                         for src, kind, i, j, qid, link in alternatives[label, heading] if src != origin]
            if {w[4] for w in witnesses} != other:
                raise ValueError("Noncanonical witness selection differs")
            residual.append((str(page), label, heading, item, count, witnesses))


def residual_summary(records):
    """A recipient contributes once per observed kind, regardless of link multiplicity."""
    by_kind = {}
    refs = defaultdict(Counter)
    overlap = 0
    for page, label, heading, item, n, witnesses in records:
        if len({w[0] for w in witnesses}) > 1:
            overlap += n
        for w in witnesses:
            refs[page][(label, heading, item, *w)] += n
    for kind in ("redirect", "section", "different_title"):
        pages, cells = set(), set()
        counts = dict(all_agree=0, mixed=0, all_disagree=0)
        pairs = 0
        for page, _, _, item, n, witnesses in records:
            subset = [w for w in witnesses if w[0] == kind]
            if subset:
                counts[agreement(item, {w[4] for w in subset})] += n
                pages.add(page)
                cells.update(w[1:4] for w in subset)
                pairs += n * len(subset)
        by_kind[kind] = dict(recipients=sum(counts.values()), **counts, pages=len(pages),
                             distinct_witness_cells=len(cells), witness_pairs=pairs)
    # One row per distinct witness cell and recipient key. The multiplicity
    # counts recipient cells compared against that particular witness.
    by_page = {p: [[*k, n] for k, n in sorted(rows.items())] for p, rows in refs.items()}
    fields = ["text", "heading", "transferred", "kind", "table", "body_row", "column",
              "witness_item", "link", "recipients"]
    return dict(by_kind=by_kind, overlapping_recipients=overlap,
                witness_fields=fields, witnesses_by_page=by_page)


def analyze(archive, lookup):
    pages = defaultdict(list)
    if len(archive.infolist()) != len(archive.NameToInfo):
        raise ValueError("Duplicate archive member")
    for member in archive.infolist():
        match = TABLE.fullmatch(member.filename)
        if match and (page := int(match[1])) % 5 == 0:
            pages[page].append(member)
    counts, summary = Counter(), Counter()
    paired, groups, other_pages = defaultdict(Counter), defaultdict(Counter), defaultdict(Counter)
    residual = []
    for page, members in pages.items():
        tables = [json.loads(archive.read(member)) for member in members]
        targets = Counter()
        for origin, table in enumerate(tables):
            if table["source"]["wiki"] != "enwiki" or int(table["source"]["page_id"]) != page:
                raise ValueError("Page mismatch")
            mask(table, lookup, counts, paired)
            counts["tables"] += 1
            header = table["header"]
            for i in range(len(header), len(table["link_status"])):
                for j, state in enumerate(table["link_status"][i]):
                    if state == "column_repeat":
                        label = clean(table["text"][i][j])
                        heading = clean(header[-1][j]) if header else ""
                        item = table["entity"][i][j]
                        targets[origin, label, heading, item] += 1
                        if lookup(label) != item:
                            counts["recipient_differs_from_display"] += 1
        if targets:
            counts["selected_fills"] += targets.total()
            names = [m.filename[5:-5] for m in members]
            sibling_check(page, tables, names, targets, summary, groups, other_pages, residual)
    expected = json.loads((HERE / "report.json").read_bytes())["refinement"]["validation"]
    for key in ("tables", "direct", "repeated", "selected_match", "selected_miss", "selected_fills",
                "selected_canonical_match", "person_match", "person_miss", "two_canonical_match", "two_canonical_miss"):
        if counts[key] != expected[key]:
            raise ValueError((key, counts[key], expected[key]))
    siblings = json.loads((HERE / "siblings.json").read_bytes())
    if (len(pages) != siblings["held_out_pages"] or summary.total() != siblings["recipients"]
            or (paired["rule_predicts"] + paired["rule_abstains"]).total() != counts["repeated"]
            or paired["rule_predicts"].total() != counts["selected_match"] + counts["selected_miss"]
            or any(siblings["same_header"][k] != v for k, v in summary.items())):
        raise ValueError("Sibling comparison differs from original report")
    breakdown = residual_summary(residual)
    if (breakdown["witnesses_by_page"].keys() != other_pages.keys()
            or sum(r[4] for r in residual) != groups["after_removing_canonical"].total()):
        raise ValueError("Residual witness counts disagree")
    return dict(validation_pages=len(pages), validation_counts=counts, display_by_rule=paired,
                display_total=paired["rule_predicts"] + paired["rule_abstains"],
                same_heading=summary, witness_decomposition=groups, after_removing_canonical_by_page=other_pages,
                residual_witnesses=breakdown,
                different_display_prediction=dict(masked=counts["rule_differs_from_display"],
                                                  recipients=counts["recipient_differs_from_display"]))


def digest(path):
    value = sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(8 * 1024**2), b""):
            value.update(block)
    return value.hexdigest()


def run(archive, index):
    release = json.loads((HERE / "release.json").read_bytes())
    ids = dict(archive=digest(archive), index=digest(index))
    report = json.loads((HERE / "report.json").read_bytes())
    if (ids["archive"] != release["sha256"] or ids["archive"] != report["sha256"]
            or ids["index"] != release["inputs"]["index"]["sha256"]):
        raise ValueError("Archive or index differs from the release")
    with closing(sqlite3.connect(index.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)) as db:
        with ZipFile(archive) as source:
            return dict(sha256=ids, **analyze(source, display_lookup(db)))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    parser.add_argument("index", type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.archive, args.index), sort_keys=True, indent=2))
