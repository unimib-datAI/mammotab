"""Extract MammoTab tables from an individual Wikipedia article."""

from dataclasses import dataclass

import wikitextparser as wtp

from utilities.tables import body, link_counts, rebuild_cells
from utilities.tokenizer import Tokenizer
from utilities.utils import clean_cell


@dataclass(frozen=True)
class ExtractionOptions:
    max_rows: int = 10000
    max_columns: int = 1000
    max_headers: int = 200
    external_context: bool = False
    min_links: int = 3


def extract_tables(page, wiki, options):
    if page.namespace != "0" or page.redirect or "{|" not in page.text:
        return
    parsed = wtp.parse(page.text)
    tokenizer = Tokenizer()
    for ordinal, source in enumerate(parsed.tables, 1):
        classes = source.attrs.get("class", "").split()
        if "wikitable" not in classes or not source.wikilinks:
            continue
        values = source.data()
        if not values or len(values) > options.max_rows:
            continue
        width = max(map(len, values))
        if not width or width > options.max_columns:
            continue
        headers = 0
        for row in source.cells():
            if not row or row[0] is None or not row[0].is_header:
                break
            headers += 1
        if headers > options.max_headers or headers >= len(values):
            continue

        table = {"caption": clean_cell(source.caption or ""), "text": [], "link": [], "cell_types": []}
        for row in values:
            text_row, link_row, types_row = [], [], []
            for value in row + [""] * (width - len(row)):
                raw = str(value or "").replace("\n", " ")
                cell = wtp.parse(raw)
                links = cell.wikilinks
                target = ""
                if len(links) == 1 and links[0].plain_text().strip() == cell.plain_text().strip():
                    target = links[0].target.strip().replace(" ", "_")
                text_row.append(clean_cell(raw))
                link_row.append(target)
                types_row.append(tokenizer.GetType(raw))
            table["text"].append(text_row)
            table["link"].append(link_row)
            table["cell_types"].append(types_row)
        table["header"] = table["text"][:headers]
        counts = link_counts(body(table, "link"))
        maximum = max(counts, default=0)
        if maximum < options.min_links:
            continue
        table["target_col"] = [column for column, count in enumerate(counts) if count == maximum]
        rebuild_cells(table)
        if options.external_context:
            table["external_context"] = {
                (section.title or ""): section.contents for section in parsed.sections
            }
        yield f"{wiki}-{page.id}-{ordinal}", table
