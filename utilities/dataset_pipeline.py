"""Generate a SemTab dataset from Wikipedia dumps and a local Wikidata index."""

from contextlib import ExitStack
import json
from pathlib import Path
import random
import tempfile

from utilities import VERSION
from utilities.augmentations import TableAugmenter
from utilities.extraction import extract_tables
from utilities.semtab import export_dataset
from utilities.tables import filter_table
from utilities.wikidata_annotations import TableAnnotator
from utilities.wikidata_index import WikidataIndex, language_for_wiki
from utilities.wikimedia_snapshots import WikipediaCatalog, wikipedia_pages


def _tables(dumps, annotator, extraction):
    for dump in dumps:
        for page in wikipedia_pages(dump, expected_wiki=annotator.wiki):
            for name, extracted in extract_tables(page, annotator.wiki, extraction):
                filtered = filter_table(extracted, annotator.language, extraction.min_links)
                if filtered is None:
                    continue
                annotated = annotator.annotate(filtered, extraction.min_links)
                if annotated is not None:
                    annotated["source"] = {"wiki": annotator.wiki, "page_id": page.id, "title": page.title}
                    yield name, annotated


def run_pipeline(dumps, index_path, output, wiki, complete, extraction, augmentations, seed, llm_model=None):
    """Stream tables into a SemTab export and publish the finished dataset as a directory."""
    dumps = sorted(map(Path, dumps))
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Dataset already exists: {output}")
    output.parent.mkdir(parents=True, exist_ok=True)
    with WikidataIndex(index_path) as index:
        if wiki not in index.wikis:
            raise ValueError(f"{wiki} is not in the index. Available sites: {', '.join(index.wikis)}")
        # Stage the dataset next to its destination so the final rename stays on one filesystem.
        with tempfile.TemporaryDirectory(prefix=".mammotab-", dir=output.parent) as scratch:
            scratch = Path(scratch)
            staging = scratch / "dataset"
            staging.mkdir()
            augmenter = TableAugmenter(augmentations, random.Random(seed), index, language_for_wiki(wiki))
            with ExitStack() as stack:
                disambiguator = None
                if llm_model:
                    from utilities.disambiguation import LocalDisambiguator

                    disambiguator = stack.enter_context(LocalDisambiguator(
                        llm_model, index, language_for_wiki(wiki), seed,
                    ))
                # Read every shard first so redirects can resolve across shard boundaries.
                catalog = stack.enter_context(WikipediaCatalog(scratch / "pages.sqlite", dumps, complete, wiki=wiki))
                annotator = TableAnnotator(index, wiki, catalog, disambiguator)
                tables = _tables(dumps, annotator, extraction)
                stats = export_dataset(tables, staging, scratch / "stats.sqlite", index, augmenter)
            manifest = {
                "version": VERSION, "wiki": wiki, "wikipedia_dumps": [dump.name for dump in dumps],
                "complete_wikipedia": complete, "wikidata_snapshot": index.metadata["snapshot"],
                "min_links": extraction.min_links, "max_rows": extraction.max_rows,
                "max_columns": extraction.max_columns, "max_headers": extraction.max_headers,
                "external_context": extraction.external_context, "augmentations": augmentations, "seed": seed,
                "llm_model": Path(llm_model).name if llm_model else None,
            }
            (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
            if output.exists():
                raise FileExistsError(f"Dataset already exists: {output}")
            staging.rename(output)
    return stats
