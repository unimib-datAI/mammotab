"""Ground local book headings in the redirects and items of a literary series."""

import re

from utilities.wikidata_index import name_key


BOOK_SECTION_STATUS = "book_section"
BOOK_SERIES = "Q277759"
LITERARY_WORK = "Q7725634"
BOOK_HEADINGS = {"book", "name", "novel", "title"}
SUBSERIES_ORDINAL = re.compile(r"([^:]+) (?:iii|ii|i): ([^:]+)")


def _title(value):
    return name_key(value.replace("’", "'"))


def book_section_item(header, visible, anchor, section_items, *, series, types, part_of_series):
    """Return one literary work supported by the exact heading and its series."""
    heading = _title(anchor)
    if not heading or _title(visible) != heading or name_key(header) not in BOOK_HEADINGS:
        return ""
    names = {heading}
    if ordinal := SUBSERIES_ORDINAL.fullmatch(heading):
        names.add(f"{ordinal[1]}: {ordinal[2]}")
    works = {
        item for item, titles in section_items
        if any(_title(title) in names for title in titles) and LITERARY_WORK in types(item)
    }
    if not works:
        return ""
    host = series()
    if not host or BOOK_SERIES not in types(host):
        return ""
    candidates = {item for item in works if host in part_of_series(item)}
    return next(iter(candidates)) if len(candidates) == 1 else ""
