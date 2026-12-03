"""Recognize contextual district redirects in California Assembly member tables."""

import re

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import title_key


ASSEMBLY_MEMBER_HEADINGS = {"assembly members", "member"}
DISTRICT_TITLE = re.compile(r"California's [1-9][0-9]?(?:st|nd|rd|th) State Assembly district")
DISTRICT_WORD = re.compile(r"\bdistricts?\b")
ELECTORAL_DISTRICT = "Q5020994"


def california_member_district_redirect(header, text, source_title, title, anchor, item, *, resolve, types, names):
    """Check whether a member name uses a district article as a contextual link."""
    if name_key(header) not in ASSEMBLY_MEMBER_HEADINGS or not title or anchor:
        return False
    source = title_key(source_title)
    if not DISTRICT_TITLE.fullmatch(source) or DISTRICT_TITLE.fullmatch(title):
        return False
    visible = name_key(text)
    if not visible or DISTRICT_WORD.search(visible) or any(char.isdecimal() for char in visible):
        return False
    kinds = types(item)
    if ELECTORAL_DISTRICT not in kinds or "Q5" in kinds:
        return False
    terminal, exists = resolve(title)
    if not exists or terminal == title or not DISTRICT_TITLE.fullmatch(terminal):
        return False
    if resolve(source) != (source, True):
        return False
    return visible not in map(name_key, names(item))
