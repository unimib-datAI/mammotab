"""Command-line entry point for MammoTab."""

import argparse
import logging
import sqlite3
import xml.etree.ElementTree as ET

from utilities import VERSION
from utilities.wikidata_index import build_index


def positive_integer(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("expected an integer greater than zero")
    return number


def augmentation(value):
    kind, separator, percentage = value.partition("=")
    if (kind not in {"acronyms", "aliases", "typos", "numbers"} or not separator
            or not percentage.isdecimal() or not 0 <= int(percentage) <= 100):
        raise argparse.ArgumentTypeError("use acronyms, aliases, typos or numbers followed by =0 through =100")
    return kind, int(percentage)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=f"MammoTab {VERSION}")
    commands = parser.add_subparsers(dest="command", required=True)
    index = commands.add_parser("index", help="Build a local Wikidata index")
    index.add_argument("snapshot", help="Wikidata JSON dump, optionally compressed")
    index.add_argument("output", help="Path for the new SQLite index")
    index.add_argument("--wiki", action="append", help="Wikipedia site ID, repeatable (default: enwiki)")
    run = commands.add_parser("run", help="Generate an offline SemTab dataset from Wikipedia dumps")
    run.add_argument("dumps", nargs="+", help="Wikipedia XML dumps or split shards")
    run.add_argument("--index", required=True, help="Local Wikidata index")
    run.add_argument("--output", required=True, help="Path for the new dataset directory or ZIP file")
    run.add_argument("--zip", action="store_true", help="Write the dataset as a compressed ZIP file")
    run.add_argument("--wiki", default="enwiki", help="Site ID of the input Wikipedia dumps")
    run.add_argument("--complete-wiki", action="store_true", help="Input files cover the edition's article namespace")
    run.add_argument("--wikipedia-title-conflicts", metavar="FILE",
                     help="UTF-8 list of absent titles with conflicting evidence, one title per line")
    run.add_argument("--quality-en-2026", action="store_true",
                     help="Apply November 2026 title and structural repairs and require linked items")
    run.add_argument("--min-links", type=positive_integer, default=3)
    run.add_argument("--max-rows", type=positive_integer, default=10000)
    run.add_argument("--max-columns", type=positive_integer, default=1000)
    run.add_argument("--max-headers", type=positive_integer, default=200)
    run.add_argument("--external-context", action="store_true")
    run.add_argument("--augment", type=augmentation, action="append", default=[], metavar="MODE=PERCENT")
    run.add_argument("--seed", type=int, default=0, help="Seed for data augmentation")
    resolution = run.add_mutually_exclusive_group()
    resolution.add_argument("--llm-model", help="Require a local GGUF model to confirm column proposals "
                            "(default: deterministic proposals on enwiki only)")
    resolution.add_argument("--no-proposals", action="store_true", help="Disable English column proposals for comparison")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")
    try:
        if args.command == "index":
            count = build_index(args.snapshot, args.output, args.wiki or ["enwiki"])
            print(f"Indexed {count:,} Wikidata items in {args.output}")
        else:
            from utilities.dataset_pipeline import run_pipeline
            from utilities.extraction import ExtractionOptions

            extraction = ExtractionOptions(
                args.max_rows, args.max_columns, args.max_headers, args.external_context, args.min_links,
            )
            result = run_pipeline(
                args.dumps, args.index, args.output, args.wiki, args.complete_wiki, extraction,
                dict(args.augment), args.seed, args.llm_model, compressed=args.zip,
                wikipedia_title_conflicts=args.wikipedia_title_conflicts, quality_en_2026=args.quality_en_2026,
                no_proposals=args.no_proposals,
            )
            print(f"Exported {result['n_tables']:,} tables in {args.output}")
    except (OSError, ValueError, sqlite3.Error, ET.ParseError) as error:
        parser.exit(1, f"mammotab: {error}\n")


if __name__ == "__main__":
    main()
