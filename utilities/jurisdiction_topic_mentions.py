"""Ground jurisdiction names linked through an election or economy article."""

import re

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import split_link


ELECTION_STATE_STATUS = "election_state"
ECONOMY_COUNTRY_STATUS = "economy_country"
GUBERNATORIAL_ELECTION = "Q15261477"
US_STATE = "Q35657"
NATIONAL_ECONOMY = "Q6456916"
COUNTRY = "Q6256"
_ELECTION_TITLE = re.compile(r"[0-9]{4} (.+) gubernatorial(?: special)? election\Z")
_ECONOMY_PREFIX = "Economy of "


def _election_place(title):
    match = _ELECTION_TITLE.fullmatch(title)
    return match[1] if match else ""


def _economy_place(title):
    return title.removeprefix(_ECONOMY_PREFIX) if title.startswith(_ECONOMY_PREFIX) else ""


def _same_place(name, item, canonical_place, types, place_type):
    forms = (name, name[4:]) if name.casefold().startswith("the ") else (name,)
    out = {match for form in forms if (match := canonical_place(form))}
    if place_type == US_STATE:
        out = {match for match in out if US_STATE in types(match)}
        if not out:
            out = {match for form in forms for qualifier in (" (state)", " (U.S. state)")
                   if (match := canonical_place(form + qualifier)) and US_STATE in types(match)}
    return out == {item}


def jurisdiction_topic_item(header, text, link, item, *, resolve_topic, canonical_place, types, countries, jurisdictions):
    """Return a jurisdiction when the visible name, title and direct claim agree."""
    role = name_key(header)
    title, fragment = split_link(link)
    if fragment or not title or not text:
        return None
    if role == "state" and (place := _election_place(title)):
        host_type, place_type = GUBERNATORIAL_ELECTION, US_STATE
        parse_place, relation, status = _election_place, jurisdictions, ELECTION_STATE_STATUS
    elif role == "country" and (place := _economy_place(title)):
        host_type, place_type = NATIONAL_ECONOMY, COUNTRY
        parse_place, relation, status = _economy_place, countries, ECONOMY_COUNTRY_STATUS
    else:
        return None
    if host_type not in types(item) or len(targets := relation(item)) != 1:
        return None
    target, = targets
    if (target == item or place_type not in types(target)
            or not _same_place(text, target, canonical_place, types, place_type)
            or not _same_place(place, target, canonical_place, types, place_type)):
        return None
    terminal, exists = resolve_topic(title)
    if not exists or not terminal:
        return None
    if terminal != title and (not (terminal_place := parse_place(terminal))
                              or not _same_place(terminal_place, target, canonical_place, types, place_type)):
        return None
    return target, status
