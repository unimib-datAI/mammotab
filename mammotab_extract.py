"""Extract Wikipedia tables and write one compressed JSON artifact per page."""

import argparse
from collections import Counter
from functools import lru_cache
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from utilities.extraction import ExtractionOptions, extract_tables
from utilities.page_artifacts import write_page
from utilities.wikimedia_snapshots import CountryData, wikipedia_pages


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    parser.add_argument("--output", type=Path, default=Path("wiki_tables"))
    parser.add_argument("--wiki", default=os.environ.get("MAMMOTAB_WIKI", "enwiki"))
    parser.add_argument("--country-data-dump", type=Path, action="append", default=[],
                        help="English Wikipedia XML shard with Country data templates, repeatable")
    args = parser.parse_args()
    country_lookup = None
    if args.country_data_dump:
        if args.wiki != "enwiki":
            parser.error("--country-data-dump requires --wiki enwiki")
        country_data = CountryData()
        for dump in args.country_data_dump:
            for page in wikipedia_pages(dump, expected_wiki=args.wiki):
                country_data.add(page)
        country_lookup = lru_cache(maxsize=1024)(country_data.lookup)
    options = ExtractionOptions(
        int(os.environ.get("MAXLINES", 10000)),
        int(os.environ.get("MAXCOLUMNS", 1000)),
        int(os.environ.get("MAXHEADERS", 200)),
        os.environ.get("ENABLE_EXTERNAL_CONTEXT", "").lower() in {"true", "1", "yes", "on"},
    )
    # Downstream stages use the dump filename as the shard name.
    destination = args.output / args.dump.name
    stats = Counter(dict.fromkeys(("tot_pages", "keep_tab", "keep_rows", "keep_cols"), 0))
    for page in wikipedia_pages(args.dump, expected_wiki=args.wiki):
        stats["tot_pages"] += 1
        tables = dict(extract_tables(page, args.wiki, options, country_lookup=country_lookup))
        if not tables:
            continue
        write_page(destination, f"diz_{page.id}.json.gz", {
            "wiki_id": page.id, "title": page.title, "wiki": args.wiki, "tables": tables,
        })
        stats["keep_tab"] += len(tables)
        stats["keep_rows"] += sum(len(table["text"]) for table in tables.values())
        stats["keep_cols"] += sum(len(table["text"][0]) for table in tables.values())
    destination.mkdir(parents=True, exist_ok=True)
    (destination / f"dump_info_{args.dump.name}.json").write_text(json.dumps(stats), encoding="utf-8")
    print(f"Extracted {stats['keep_tab']:,} tables")


if __name__ == "__main__":
    main()
