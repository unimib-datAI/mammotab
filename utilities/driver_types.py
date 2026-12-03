"""Use exact person and occupation evidence for an unlinked auto-racing roster."""

import re

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import title_key


RACING_DRIVER = "Q378622"
AUTO_RACING = "Q5386"
_DRIVER_HEADERS = {
    ("no.", "driver", "team", "make"),
    ("grid", "", "driver", "manufacturer", "owner"),
}
_PERSON_NAME = re.compile(r"[^\W\d_]+(?:[ .’'\-]+[^\W\d_]+)+\.?")


def refine_driver_type(headings, column, current, text, links, items, statuses, *, source_title, canonical_item,
                       types, sports, occupations, ancestors, row_threshold):
    """Return a driver CTA only if exact authored roster names independently support it."""
    roles = tuple(map(name_key, headings))
    if (current or roles not in _DRIVER_HEADERS or roles[column] != "driver" or not text
            or any(links) or any(items) or any(status != "unlinked" for status in statuses)):
        return None
    labels = tuple(map(name_key, text))
    if any(not _PERSON_NAME.fullmatch(value) for value in labels):
        return None
    source = canonical_item(title_key(source_title))
    if not source or AUTO_RACING not in sports(source):
        return None

    people = votes = 0
    drivers = set()
    for value in text:
        person = canonical_item(title_key(value))
        if not person:
            continue
        kinds = types(person)
        if "Q22808320" in kinds:  # Wikimedia human name disambiguation page
            continue
        if "Q5" not in kinds:
            return None
        people += 1
        if any(occupation == RACING_DRIVER or RACING_DRIVER in ancestors(occupation, 3)
               for occupation in occupations(person)):
            drivers.add(person)
            votes += 1
    coverage = votes / len(text)
    if len(drivers) >= 5 and 10 * people >= 9 * len(text) and coverage >= max(2 / 3, row_threshold):
        return RACING_DRIVER, coverage
    return None
