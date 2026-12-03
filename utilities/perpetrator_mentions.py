"""Ground an explicit perpetrator mention in an incident's direct Wikidata evidence."""

from utilities.wikidata_index import name_key


PERPETRATOR_STATUS = "row_p8031"
_HUMAN = "Q5"
_ACTORS = {_HUMAN, "Q43229", "Q16334295", "Q95074"}
_COLLECTIONS = {"Q13406463", "Q4167410"}
_INCIDENTS = {"Q1190554", "Q1656682", "Q83267", "Q1174599", "Q149086", "Q3199915"}


def perpetrator_mention(header, text, item, *, hierarchy, types, perpetrators, names):
    """Keep other links, reject an event/list, or identify its uniquely named human actor."""
    if name_key(header) != "perpetrator":
        return None
    category = hierarchy(item)
    if _ACTORS.intersection(category):
        return None
    if _COLLECTIONS.intersection(category):
        return ""
    if not _INCIDENTS.intersection(category):
        return None
    visible = name_key(text)
    if not visible:
        return ""
    proven = {candidate for candidate in perpetrators(item)
              if candidate != item and _HUMAN in types(candidate)
              and visible in {name_key(value) for value in names(candidate)}}
    return next(iter(proven)) if len(proven) == 1 else ""
