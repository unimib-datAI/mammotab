"""Refine venue column types with directly linked, independently typed venues."""

from collections import Counter

from utilities.wikidata_index import entity_number, name_key


STADIUM = "Q483110"
SPORTS_VENUE = "Q1076486"
VENUE_TYPES = {"stadium": (STADIUM, SPORTS_VENUE), "arena": (SPORTS_VENUE,)}
VENUE_TYPE_PARENT_HOPS = 3


def refined_venue_type(header, current, items, types, statuses, *, ancestors, direct_evidence, row_threshold):
    """Return a more specific venue type and its direct coverage over all body rows."""
    candidates = VENUE_TYPES.get(name_key(header or ""))
    if not candidates or not current:
        return None

    direct_counts = Counter()
    distinct_types = {}
    for item, kinds, status in zip(items, types, statuses):
        if kinds and status in direct_evidence and entity_number(item) is not None:
            direct_counts[item] += 1
            distinct_types[item] = kinds
    if len(distinct_types) < 3:
        return None

    current_parents = ancestors(current, None)
    for kind in candidates:
        parents = ancestors(kind, None)
        if kind == current or current not in parents or kind in current_parents:
            continue
        if kind == STADIUM and SPORTS_VENUE not in parents:
            continue
        supporting_items = {
            item for item, kinds in distinct_types.items()
            if any(instance == kind or kind in ancestors(instance, VENUE_TYPE_PARENT_HOPS) for instance in kinds)
        }
        if len(supporting_items) < 3 or 5 * len(supporting_items) < 3 * len(distinct_types):
            continue
        coverage = sum(direct_counts[item] for item in supporting_items) / len(items)
        if coverage >= row_threshold:
            return kind, coverage
    return None
