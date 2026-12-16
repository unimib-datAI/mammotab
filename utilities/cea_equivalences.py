"""Publish reviewed CEA alternatives and normalize submissions before exact scoring.

This module also runs standalone with only the Python standard library.
"""

import argparse
import csv
import json
from pathlib import Path


# The 2026-11 English review identified two records for one Birmingham City
# player. This is a local scoring policy, not a Wikidata redirect.
_CELLS = {
    "enwiki-65265844-36": (8, 1),
    "enwiki-79776255-8": (8, 1),
    "enwiki-80452962-1": (79, 0),
    "enwiki-83576779-1": (19, 1),
}
_CANONICAL = "Q105718143"
_ALTERNATIVE = "Q141872481"
_NAME = "Lily Crosthwaite"
_SNAPSHOT = "wikidata-20261123-all.json.bz2"
_PREFIXES = ("", "http://www.wikidata.org/entity/", "https://www.wikidata.org/entity/")


def _reviewed_release(manifest):
    shards = manifest.get("wikipedia_dumps")
    return (manifest.get("wiki") == "enwiki" and manifest.get("wikidata_snapshot") == _SNAPSHOT
            and manifest.get("quality", {}).get("profile") == "enwiki-20261101"
            and (bool(manifest.get("llm_model")) or manifest.get("column_evidence_policy") == "column-evidence-v2")
            and bool(shards)
            and all(name.startswith("enwiki-2026-11-01-") for name in shards))


def _entry(name):
    row, column = _CELLS[name]
    return dict(table_id=name, row=row, column=column, canonical=_CANONICAL, alternative=_ALTERNATIVE)


class ReviewedCEA:
    """Observe final tables without changing predictions, thresholds or statistics."""

    def __init__(self):
        self._matched = set()

    def observe(self, name, table):
        if name not in _CELLS:
            return
        row, col = _CELLS[name]
        i = len(table["header"]) + row
        if (i < len(table["text"]) and col < len(table["text"][i])
                and table["text"][i][col] == _NAME and table["link"][i][col] == "Lily_Crosthwaite"
                and table["link_status"][i][col] in {"llm", "column_evidence"}
                and table["entity"][i][col] == _CANONICAL):
            self._matched.add(name)

    def tables(self, tables):
        for name, table in tables:
            self.observe(name, table)
            yield name, table

    def publish(self, manifest, index):
        if not self._matched or not _reviewed_release(manifest):
            return
        for qid in (_CANONICAL, _ALTERNATIVE):
            if not index.has_item(qid) or _NAME not in index.names(qid, "en"):
                raise ValueError(f"Unverified CEA equivalent in snapshot: {qid}")
        manifest["cea_equivalences"] = [_entry(name) for name in sorted(self._matched)]


def scoring_rules(manifest):
    """Build only the coordinate-specific rules attested by this release."""
    entries = manifest.get("cea_equivalences", [])
    if not isinstance(entries, list) or (entries and not _reviewed_release(manifest)):
        raise ValueError("Invalid CEA equivalences for this release")
    rules = {}
    for entry in entries:
        name = entry["table_id"]
        row, col = entry["row"], entry["column"]
        key = (name, str(row), str(col))
        if (name not in _CELLS or type(row) is not int or type(col) is not int
                or entry != _entry(name) or key in rules):
            raise ValueError(f"Unexpected CEA equivalence at {key}")
        rules[key] = {prefix + entry["alternative"]: prefix + entry["canonical"] for prefix in _PREFIXES}
    return rules


def normalize(rows, rules):
    """Yield one row per input row, retaining the original QID or IRI notation."""
    for number, row in enumerate(rows, 1):
        if len(row) != 4:
            raise ValueError(f"Expected four CEA fields at record {number}")
        name, i, j, prediction = row
        mapping = rules.get((name, i, j))
        if mapping and prediction in mapping:
            yield [name, i, j, mapping[prediction]]
        else:
            yield row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    parser.add_argument("submission", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rules = scoring_rules(json.loads(args.manifest.read_bytes()))
    if not rules:
        parser.error("The manifest contains no reviewed CEA equivalences")
    with args.submission.open(encoding="utf-8-sig", newline="") as src:
        with args.output.open("x", encoding="utf-8", newline="") as dst:
            csv.writer(dst).writerows(normalize(csv.reader(src, strict=True), rules))


if __name__ == "__main__":
    main()
