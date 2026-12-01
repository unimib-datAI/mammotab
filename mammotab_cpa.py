"""Export directed column-property annotations from enriched page artifacts."""

import argparse
import csv
import os
from pathlib import Path

from dotenv import load_dotenv

from utilities.page_artifacts import pages_in
from utilities.tables import body
from utilities.wikidata_annotations import PredicateAnnotator
from utilities.wikidata_index import WikidataIndex


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", nargs="?", type=Path, default=Path("wiki_tables_enriched"))
    parser.add_argument("--index", default=os.environ.get("MAMMOTAB_INDEX", "wikidata.sqlite"))
    parser.add_argument("--output", type=Path, default=Path("cpa_gt.csv"))
    args = parser.parse_args()
    with WikidataIndex(args.index) as index, args.output.open("w", encoding="utf-8", newline="") as stream:
        writer = csv.writer(stream)
        annotator = PredicateAnnotator(index)
        for _, page in pages_in(args.source, recursive=True):
            for name, table in page["tables"].items():
                for (left, right), property_id in annotator.annotate(body(table, "entity")).items():
                    writer.writerow((name, left, right, property_id))


if __name__ == "__main__":
    main()
