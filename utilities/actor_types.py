"""Refine human column types where linked occupations support an actor role."""

from collections import Counter

from utilities.wikidata_index import entity_number


HUMAN_TYPE = "Q5"
ACTOR_TYPE = "Q33999"
ACTOR_HEADINGS = {"actor", "actors"}
OCCUPATION_PARENT_HOPS = 3


def refine_actor_type(heading, current_type, entities, *, occupations, ancestors, row_threshold):
    """Return the actor type and total-row coverage when the evidence supports it."""
    if current_type != HUMAN_TYPE or (heading or "").strip().casefold() not in ACTOR_HEADINGS:
        return None

    counts = Counter(entities)
    known = {item for item in counts if entity_number(item) is not None}
    if len(known) < 3:
        return None

    supporters = {
        item for item in known
        if any(occupation == ACTOR_TYPE or ACTOR_TYPE in ancestors(occupation, OCCUPATION_PARENT_HOPS)
               for occupation in occupations(item))
    }
    if 20 * len(supporters) < 19 * len(known):
        return None
    coverage = sum(counts[item] for item in supporters) / sum(counts.values())
    if coverage >= row_threshold:
        return ACTOR_TYPE, coverage
    return None
