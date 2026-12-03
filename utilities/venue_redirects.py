"""Keep a team's item out of a venue cell when a venue article redirects there."""

import re

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import split_link


VENUE_ROLES = {"stadium", "arena"}
VENUE_TITLE_WORD = re.compile(r"\b(?:stadium|arena)\b", re.IGNORECASE)
SPORTS_TEAM_TYPES = {"Q847017", "Q12973014"}  # sports club, sports team
VENUE_TYPES = {"Q1076486", "Q17350442"}  # sports venue, venue


def venue_redirect_conflicts(method, header, link, item, *, hierarchy):
    """Check whether an ordinary stadium or arena redirect resolves only to a team."""
    if method != "redirect" or name_key(header) not in VENUE_ROLES:
        return False
    title, _ = split_link(link)
    if not VENUE_TITLE_WORD.search(title):
        return False
    target_types = hierarchy(item)
    return bool(SPORTS_TEAM_TYPES.intersection(target_types) and not VENUE_TYPES.intersection(target_types))
