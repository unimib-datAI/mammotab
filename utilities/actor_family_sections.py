"""Resolve actors named by exact Wikipedia sections within a family article."""

from utilities.actor_types import ACTOR_HEADINGS, ACTOR_TYPE, HUMAN_TYPE
from utilities.wikidata_index import name_key


FAMILY = "Q8436"
FAMILY_SECTION_ACTOR_STATUS = "section_actor"


def actor_family_section_item(header, text, anchor, host_item, *, exact_redirects, label_candidates, label, types, occupations):
    """Return the corroborated actor, an abstention, or None outside the rule's scope."""
    if name_key(header or "") not in ACTOR_HEADINGS:
        return None
    visible = name_key(text)
    if not visible or visible != name_key(anchor) or FAMILY not in types(host_item):
        return None

    # A name alone cannot identify a person within a family article.
    if tuple(map(name_key, exact_redirects())) != (visible,):
        return ""
    exact = {item for item in label_candidates(text) if name_key(label(item)) == visible}
    if len(exact) != 1:
        return ""
    item, = exact
    return item if HUMAN_TYPE in types(item) and ACTOR_TYPE in occupations(item) else ""
