"""Export enriched MammoTab pages in the SemTab dataset format."""

import argparse
import os
from pathlib import Path
import random
import shutil
import tempfile

from dotenv import load_dotenv

from utilities.augmentations import TableAugmenter
from utilities.page_artifacts import normalize_page_table, pages_in
from utilities.semtab import export_dataset
from utilities.tables import body, link_counts
from utilities.wikidata_index import WikidataIndex, language_for_wiki


ENVIRONMENT = {
    "acronyms": ("ADDACRONIMS", "ADDACRONIMSPERCENT", 70),
    "aliases": ("ADDALIASES", "ADDALIASESPERCENT", 70),
    "typos": ("ADDTYPOS", "ADDTYPOSPERCENT", 50),
    "numbers": ("APPROXIMATENUMBERS", "APPROXIMATENUMBERSPERCENT", 30),
}


def eligible_tables(directory, wiki):
    for path, page in pages_in(directory, recursive=True):
        if page.get("wiki", wiki) != wiki:
            raise ValueError(f"{path} belongs to {page['wiki']}, expected {wiki}")
        for name, table in page["tables"].items():
            normalize_page_table(table)
            if max(link_counts(body(table, "entity")), default=0) >= 3:
                yield name, table


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--index", default=os.environ.get("MAMMOTAB_INDEX", "wikidata.sqlite"))
    parser.add_argument("--wiki", default=os.environ.get("MAMMOTAB_WIKI", "enwiki"))
    parser.add_argument("--seed", type=int, default=0)
    args = parser.parse_args()
    settings = {}
    for kind, (enabled, percent, default) in ENVIRONMENT.items():
        if os.environ.get(enabled, "").lower() in {"true", "1", "yes", "on"}:
            settings[kind] = int(os.environ.get(percent, default))
            if not 0 <= settings[kind] <= 100:
                parser.error(f"{percent} must be between 0 and 100")
    args.output.parent.mkdir(parents=True, exist_ok=True)
    if args.output.exists() and (not args.output.is_dir() or any(args.output.iterdir())):
        parser.error(f"Choose a new or empty output directory: {args.output}")
    with WikidataIndex(args.index) as index, tempfile.TemporaryDirectory(
        prefix=".mammotab-semtab-", dir=args.output.parent,
    ) as temporary:
        temporary = Path(temporary)
        if args.wiki not in index.wikis:
            parser.error(f"{args.wiki} is not in this Wikidata index")
        staging = temporary / "dataset"
        staging.mkdir()
        augmenter = TableAugmenter(settings, random.Random(args.seed), index, language_for_wiki(args.wiki))
        stats = export_dataset(eligible_tables(args.source, args.wiki), staging, temporary / "stats.sqlite",
                               index, augmenter, wiki=args.wiki)
        staging.rename(args.output)
    shutil.copyfile(args.output / "mammostats_semtab.json", "mammostats_semtab.json")
    print(f"Exported {stats['n_tables']:,} tables")


if __name__ == "__main__":
    main()
