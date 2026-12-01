"""Summarize enriched MammoTab pages with the same metrics used by export."""

import argparse
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from utilities.page_artifacts import normalize_page_table, pages_in
from utilities.semtab import DatasetStats


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--output", type=Path, default=Path("mammostats.json"))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="mammotab-stats-") as directory:
        with closing(sqlite3.connect(Path(directory) / "stats.sqlite")) as connection:
            stats = DatasetStats(connection)
            for _, page in pages_in(args.source, recursive=True):
                for table in page["tables"].values():
                    stats.add(normalize_page_table(table))
            summary = stats.summary()
    formatted = json.dumps(summary, indent=2) + "\n"
    args.output.write_text(formatted, encoding="utf-8")
    print(formatted, end="")


if __name__ == "__main__":
    main()
