"""Generate a SemTab dataset from Wikipedia dumps and a local Wikidata index."""

from contextlib import ExitStack
from functools import lru_cache
import gzip
from itertools import groupby
import json
import logging
import os
from pathlib import Path
import random
from shutil import copyfileobj
import tempfile
from time import monotonic
from zipfile import ZIP_DEFLATED, ZipFile

from utilities import VERSION
from utilities.augmentations import TableAugmenter
from utilities.column_headings import align_projected_headings
from utilities.disambiguation import POLICY, ColumnEvidence
from utilities.extraction import extract_tables
from utilities.semtab import export_dataset
from utilities.tables import filter_table, filter_with_repair
from utilities.wikidata_annotations import TableAnnotator
from utilities.wikidata_index import WikidataIndex, language_for_wiki
from utilities.wikimedia_snapshots import WikipediaCatalog, read_title_conflicts, wikipedia_pages


LOGGER = logging.getLogger(__name__)


def extract_filtered_tables(dumps, wiki, extraction, *, country_lookup=None, quality_en_2026=False):
    """Stream filtered tables with their original Wikipedia source."""
    language = language_for_wiki(wiki)
    filtered_count = 0
    for position, dump in enumerate(dumps, 1):
        LOGGER.info("Extracting Wikipedia shard %d/%d: %s", position, len(dumps), dump)
        next_report = monotonic() + 60
        for count, page in enumerate(wikipedia_pages(dump, expected_wiki=wiki), 1):
            for name, extracted in extract_tables(page, wiki, extraction, country_lookup=country_lookup):
                filtered = (filter_with_repair(name, extracted, language, extraction.min_links)
                            if quality_en_2026 else filter_table(extracted, language, extraction.min_links))
                if filtered is not None:
                    filtered["source"] = {"wiki": wiki, "page_id": page.id, "title": page.title}
                    align_projected_headings(filtered)
                    filtered_count += 1
                    yield name, filtered
            now = monotonic()
            if now >= next_report:
                LOGGER.info("Read %s pages from this shard and filtered %s tables so far",
                            f"{count:,}", f"{filtered_count:,}")
                next_report = now + 60


def _table_page(pair):
    name, table = pair
    source = table.get("source", {})
    page_id = source.get("page_id")
    return (source.get("wiki"), page_id) if page_id else name


def _annotate_tables(tables, annotator, min_links):
    next_report = monotonic() + 60
    count, exported = 0, 0
    for _, page in groupby(tables, key=_table_page):
        source_tables = list(page)
        annotated = annotator.annotate_page(source_tables, min_links)
        count += len(source_tables)
        exported += len(annotated)
        yield from annotated
        now = monotonic()
        if now >= next_report:
            LOGGER.info("Annotated %s filtered tables and exported %s", f"{count:,}", f"{exported:,}")
            next_report = now + 60


def run_pipeline(dumps, index_path, output, wiki, complete, extraction, augmentations, seed, llm_model=None,
                 *, catalog=None, filtered_tables=None, compressed=False, compression_level=1,
                 wikipedia_title_conflicts=None, quality_en_2026=False, no_proposals=False):
    """Export from raw dumps or filtered tables and a catalog prepared from the same dumps."""
    if llm_model is not None and no_proposals:
        raise ValueError("A model veto requires column proposals")
    dumps = sorted(map(Path, dumps))
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Dataset already exists: {output}")
    if wikipedia_title_conflicts and not complete:
        raise ValueError("Title conflicts require a complete Wikipedia snapshot")
    conflicts, conflict_source = read_title_conflicts(wikipedia_title_conflicts) if wikipedia_title_conflicts else ((), None)
    if quality_en_2026 and (wiki != "enwiki" or not complete or filtered_tables is not None or augmentations):
        raise ValueError("The English 2026 quality profile requires complete unaugmented XML input")
    output.parent.mkdir(parents=True, exist_ok=True)
    with WikidataIndex(index_path) as index:
        if wiki not in index.wikis:
            raise ValueError(f"{wiki} is not in the index. Available sites: {', '.join(index.wikis)}")
        # Stage the dataset next to its destination so the final rename stays on one filesystem.
        with tempfile.TemporaryDirectory(prefix=".mammotab-", dir=output.parent) as scratch:
            scratch = Path(scratch)
            staging = scratch / "dataset"
            staging.mkdir()
            archive_path = scratch / "dataset.zip"
            augmenter = TableAugmenter(augmentations, random.Random(seed), index, language_for_wiki(wiki))
            with ExitStack() as stack:
                disambiguator = None
                if llm_model is not None:
                    from utilities.disambiguation import LocalDisambiguator

                    disambiguator = stack.enter_context(LocalDisambiguator(
                        llm_model, index, language_for_wiki(wiki), seed,
                    ))
                # The heading vocabulary and role checks in this policy are English.
                elif wiki == "enwiki" and not no_proposals:
                    disambiguator = ColumnEvidence(index, language_for_wiki(wiki))
                if catalog is None:
                    # Read every shard first so redirects can resolve across shard boundaries.
                    catalog = stack.enter_context(WikipediaCatalog(scratch / "pages.sqlite", dumps, complete, wiki=wiki))
                quality = None
                if quality_en_2026:
                    from utilities.release_quality import ReleaseQuality
                    from utilities.title_conflicts import load_title_conflicts

                    conflicts = load_title_conflicts(catalog=catalog, include_additional=True).union(conflicts)
                    quality = ReleaseQuality(extraction.min_links, conflicts)
                annotator = TableAnnotator(index, wiki, catalog, disambiguator, wikipedia_title_conflicts=conflicts)
                if filtered_tables is None:
                    country_data = getattr(catalog, "country_data", None)
                    country_lookup = lru_cache(maxsize=1024)(country_data.lookup) if country_data is not None else None
                    filtered_tables = extract_filtered_tables(
                        dumps, wiki, extraction, country_lookup=country_lookup, quality_en_2026=quality_en_2026,
                    )
                tables = _annotate_tables(filtered_tables, annotator, extraction.min_links)
                archive = (stack.enter_context(ZipFile(archive_path, "x", ZIP_DEFLATED, compresslevel=compression_level))
                           if compressed else None)
                if quality is not None:
                    tables = quality.select(tables)
                if quality is not None and disambiguator is not None:
                    from utilities.cea_equivalences import ReviewedCEA

                    reviewed = ReviewedCEA()
                    tables = reviewed.tables(tables)
                stats = export_dataset(tables, staging, scratch / "stats.sqlite", index, augmenter, archive=archive)
                manifest = {
                    "version": VERSION, "wiki": wiki, "wikipedia_dumps": [dump.name for dump in dumps],
                    "complete_wikipedia": complete, "wikidata_snapshot": index.metadata["snapshot"],
                    "wikidata_index_version": index.version,
                    "min_links": extraction.min_links, "max_rows": extraction.max_rows,
                    "max_columns": extraction.max_columns, "max_headers": extraction.max_headers,
                    "external_context": extraction.external_context, "augmentations": augmentations, "seed": seed,
                    "llm_model": Path(llm_model).name if llm_model else None,
                }
                if disambiguator is not None:
                    manifest["llm_policy" if llm_model else "column_evidence_policy"] = POLICY
                if quality is not None:
                    manifest["quality"] = quality.summary()
                    if disambiguator is not None:
                        reviewed.publish(manifest, index)
                if conflict_source is not None:
                    manifest["wikipedia_title_conflicts"] = conflict_source
                (staging / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
                if archive is not None:
                    for member in sorted(staging.rglob("*")):
                        if not member.is_file():
                            continue
                        name = member.relative_to(staging)
                        if member.suffix == ".gz":
                            with gzip.open(member, "rb") as source, archive.open(
                                name.with_suffix("").as_posix(), "w", force_zip64=True,
                            ) as target:
                                copyfileobj(source, target, 1024 * 1024)
                        else:
                            archive.write(member, name)
            if output.exists():
                raise FileExistsError(f"Dataset already exists: {output}")
            if compressed:
                os.link(archive_path, output)
            else:
                staging.rename(output)
    return stats
