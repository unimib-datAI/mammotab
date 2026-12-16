"""Stream annotated tables and dataset statistics to SemTab output files."""

from collections import Counter
from contextlib import ExitStack, closing
import csv
import gzip
from io import TextIOWrapper
import json
from pathlib import Path
import sqlite3

from utilities.augmentations import COUNTERS
from utilities.tables import body
from utilities.wikidata_annotations import ROW_INFERRED_STATUSES, PredicateAnnotator
from utilities.wikidata_index import entity_number


METRICS = (
    "n_tables", "ne_cols", "lit_cols", "cells", "rows", "cols", "tot_linked_cell",
    "entities_found", "entities_not_found", "entities_inferred", "industry_disambiguations",
    "types_found", "types_not_found", "mentions", "nils",
    "count_with_header", "count_with_caption", "generic_types", "specific_types",
    "filtered_types", "found_perfect_types", "tot_cols_with_types",
    "count_single_domain", "count_multi_domain", "llm_attempts", "llm_links",
    "column_evidence_attempts", "column_evidence_links",
    *(metric for pair in COUNTERS.values() for metric in pair),
)


class DatasetStats:
    def __init__(self, connection):
        self.connection = connection
        self.connection.execute("CREATE TABLE entities (id INTEGER PRIMARY KEY)")
        self.totals = Counter(dict.fromkeys(METRICS, 0))
        self.dimensions = {}

    def add(self, table):
        entity_rows = body(table, "entity")
        rows, columns = len(entity_rows), len(table["text"][0])
        self.totals["n_tables"] += 1
        self.totals["rows"] += rows
        self.totals["cols"] += columns
        self.totals["cells"] += rows * columns
        for name, value in (("rows", rows), ("cols", columns)):
            self.dimensions[f"min_{name}"] = min(value, self.dimensions.get(f"min_{name}", value))
            self.dimensions[f"max_{name}"] = max(value, self.dimensions.get(f"max_{name}", value))
        for column in range(columns):
            tag = table["tags"].get(str(column), {}).get("tags", {}).get("col_type")
            if tag in {"NE", "LIT"}:
                self.totals[f"{tag.lower()}_cols"] += 1
        self.totals["mentions"] += sum(bool(item) for row in entity_rows for item in row)
        self.totals.update({key: table["stats"][key] for key in METRICS if key in table["stats"]})
        items = {entity_number(item) for row in entity_rows for item in row}
        items.discard(None)
        self.connection.executemany("INSERT OR IGNORE INTO entities VALUES (?)", ((item,) for item in items))

    def summary(self):
        unique, = self.connection.execute("SELECT COUNT(*) FROM entities").fetchone()
        dimensions = dict.fromkeys(("min_rows", "max_rows", "min_cols", "max_cols"), 0)
        return {**self.totals, **dimensions, **self.dimensions, "all_entities": unique}


def _iri(item):
    if entity_number(item) is not None:
        return f"http://www.wikidata.org/entity/{item}"
    return item or "UNKNOWN"


def _annotation_rows(name, table, predicates, *, wiki=None):
    entities = body(table, "entity")
    links = body(table, "link")
    has_inferences = table.get("stats", {}).get("entities_inferred")
    statuses = list(zip(*body(table, "link_status"))) if has_inferences else None
    for column, (items, targets) in enumerate(zip(zip(*entities), zip(*links))):
        annotated_column = (any(item and status not in ROW_INFERRED_STATUSES for item, status in zip(items, statuses[column]))
                            if statuses else any(items))
        for row, (item, link) in enumerate(zip(items, targets)):
            if annotated_column or link or item:
                yield "CEA", (name, row, column, _iri(item))
    for column, value in enumerate(table["col_type_perfect"]):
        yield "CTA", (name, column, _iri(value))
    for (left, right), property_id in predicates.annotate_table(table, wiki=wiki).items():
        yield "CPA", (name, left, right, property_id)


def _open_table(directory, archive, name, *, newline=None):
    if archive is None:
        return (directory / name).open("x", encoding="utf-8", newline=newline)
    if name in archive.NameToInfo:
        raise FileExistsError(name)
    return TextIOWrapper(archive.open(name, "w"), encoding="utf-8", newline=newline)


def export_dataset(tables, directory, stats_database, index, augmenter, *, archive=None, wiki=None):
    """Write all products in one pass through the annotated table stream."""
    directory = Path(directory)
    labels = ("tables", "json", "gt", "target") if archive is None else ("gt", "target")
    for label in labels:
        (directory / label).mkdir()
    predicates = PredicateAnnotator(index)
    with ExitStack() as stack:
        connection = stack.enter_context(closing(sqlite3.connect(stats_database)))
        stats = DatasetStats(connection)
        writers = {}
        for task in ("CEA", "CTA", "CPA"):
            for label in ("gt", "target"):
                path = directory / label / f"{task}_mammotab_{label}.csv"
                if archive is None:
                    stream = path.open("w", encoding="utf-8", newline="")
                else:
                    stream = gzip.open(path.with_suffix(".csv.gz"), "wt", encoding="utf-8", newline="", compresslevel=1)
                writers[task, label] = csv.writer(stack.enter_context(stream))
        for name, table in tables:
            if not name or Path(name).name != name or name in {".", ".."}:
                raise ValueError(f"Invalid table ID: {name!r}")
            augmenter.apply(table)
            text = body(table, "text")
            with _open_table(directory, archive, f"tables/{name}.csv", newline="") as stream:
                writer = csv.writer(stream)
                writer.writerow(f"col{column}" for column in range(len(text[0])))
                writer.writerows(text)
            with _open_table(directory, archive, f"json/{name}.json") as stream:
                json.dump(table, stream, ensure_ascii=False)
            for task, row in _annotation_rows(name, table, predicates, wiki=wiki):
                writers[task, "gt"].writerow(row)
                writers[task, "target"].writerow(row[:-1])
            stats.add(table)
        summary = stats.summary()
    (directory / "mammostats_semtab.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary
