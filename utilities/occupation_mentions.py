"""Ground explicit occupations linked to the name of an organization."""

from utilities.wikidata_index import entity_number, name_key
from utilities.wikimedia_snapshots import title_key


OCCUPATION_HEADINGS = {"job", "occupation", "profession"}
OCCUPATION_CLASSES = {"Q12737077", "Q28640"}
ORGANIZATION = "Q43229"


def occupation_mention(header, text, item, *, hierarchy, names, canonical_item, label, types):
    """Return a directly typed occupation with an exact title and primary label."""
    if name_key(header) not in OCCUPATION_HEADINGS or entity_number(item) is None:
        return ""
    visible = name_key(text)
    if (not visible or ORGANIZATION not in hierarchy(item)
            or any(visible == name_key(name) for name in names(item))):
        return ""

    candidate = canonical_item(title_key(text))
    if (candidate and candidate != item and name_key(label(candidate)) == visible
            and OCCUPATION_CLASSES.intersection(types(candidate))):
        return candidate
    return ""
