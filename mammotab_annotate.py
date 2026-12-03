"""Annotate a shard of filtered Wikipedia tables using the local Wikidata index."""

import argparse
from collections import Counter
from contextlib import ExitStack
import json
import os
from pathlib import Path
import tempfile

from dotenv import load_dotenv

from utilities.page_artifacts import normalize_page_table, pages_in, write_page
from utilities.tables import classify_columns
from utilities.wikidata_annotations import TableAnnotator
from utilities.wikidata_index import WikidataIndex, entity_number, language_for_wiki
from utilities.wikimedia_snapshots import WikipediaCatalog


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("shard")
    parser.add_argument("output", type=Path)
    parser.add_argument("--index", default=os.environ.get("MAMMOTAB_INDEX", "wikidata.sqlite"))
    parser.add_argument("--wiki", default=os.environ.get("MAMMOTAB_WIKI", "enwiki"))
    parser.add_argument("--wikipedia-dump", action="append", default=[])
    parser.add_argument("--complete-wiki", action="store_true")
    args = parser.parse_args()
    if args.complete_wiki and not args.wikipedia_dump:
        parser.error("--complete-wiki requires the Wikipedia dump files")
    destination = args.output / args.shard
    stats, mappings = Counter(), {}
    with ExitStack() as stack:
        index = stack.enter_context(WikidataIndex(args.index))
        if args.wiki not in index.wikis:
            parser.error(f"{args.wiki} is not in this Wikidata index")
        catalog = None
        if args.wikipedia_dump:
            temporary = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="mammotab-pages-")))
            try:
                catalog = stack.enter_context(WikipediaCatalog(
                    temporary / "pages.sqlite", args.wikipedia_dump, args.complete_wiki, wiki=args.wiki,
                ))
            except ValueError as error:
                parser.error(str(error))
        annotator = TableAnnotator(index, args.wiki, catalog)
        for path, page in pages_in(args.source / args.shard):
            if page.get("wiki", args.wiki) != args.wiki:
                parser.error(f"{path} belongs to {page['wiki']}, expected {args.wiki}")
            for table in page["tables"].values():
                normalize_page_table(table)
                if page.get("title"):
                    table.setdefault("source", {}).setdefault("title", page["title"])
                classify_columns(table, language_for_wiki(args.wiki))
            tables = {}
            for name, annotated in annotator.annotate_page(page["tables"].items()):
                stats.update(annotated["stats"])
                # The shard-wide dictionary contains links backed by sitelinks.
                # Contextual matches belong to the individual table.
                for links, entities, statuses in zip(annotated["link"], annotated["entity"], annotated["link_status"]):
                    for link, entity, status in zip(links, entities, statuses):
                        if status in {"title", "redirect"} and entity_number(entity) is not None:
                            mappings[link] = entity
                tables[name] = annotated
            if tables:
                write_page(destination, path.name, {**page, "tables": tables})
    destination.mkdir(parents=True, exist_ok=True)
    (destination / f"entype_info_{Path(args.shard).name}.json").write_text(json.dumps(stats), encoding="utf-8")
    dictionary_directory = Path("entities_dictionaries")
    dictionary_directory.mkdir(exist_ok=True)
    dictionary = dictionary_directory / f"entities_diz_{Path(args.shard).name}.json"
    dictionary.write_text(json.dumps(mappings, ensure_ascii=False), encoding="utf-8")


if __name__ == "__main__":
    main()
