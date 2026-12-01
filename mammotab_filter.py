"""Filter previously extracted MammoTab page artifacts."""

import argparse
from pathlib import Path

from utilities.page_artifacts import normalize_page_table, pages_in, write_page
from utilities.tables import filter_table
from utilities.wikidata_index import language_for_wiki


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("shard")
    parser.add_argument("output", type=Path)
    parser.add_argument("--wiki", default="enwiki", help="Site ID for artifacts without one")
    args = parser.parse_args()
    kept = total = 0
    for path, page in pages_in(args.source / args.shard):
        language = language_for_wiki(page.get("wiki", args.wiki))
        tables = {}
        for name, extracted in page["tables"].items():
            total += 1
            filtered = filter_table(normalize_page_table(extracted), language)
            if filtered is not None:
                tables[name] = filtered
        if tables:
            kept += len(tables)
            write_page(args.output / args.shard, path.name, {**page, "tables": tables})
    print(f"Kept {kept:,} of {total:,} tables")


if __name__ == "__main__":
    main()
