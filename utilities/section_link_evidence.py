"""Recognize links used to navigate within a grouped Wikipedia article."""

import re

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import title_key


_DASH_SPACING = re.compile(r"\s*([–—])\s*")
_DATED_BY_ELECTION = re.compile(r"(?:18|19|20)[0-9]{2} ([^#():]+) by-election")
_ELECTORAL_DISTRICTS = {"Q192611", "Q17202187"}
_ELECTIONS = {"Q40231", "Q1057954", "Q2618461", "Q1076105"}


def _section_name(value):
    return _DASH_SPACING.sub(r"\1", name_key(value))


def by_election_self_navigation(header, text, source_title, title, anchor):
    """Recognize a constituency label navigating to a grouped article section."""
    host = title_key(source_title)
    if name_key(header) != "by-election" or title != host or not host.startswith("By-elections to the "):
        return False
    heading = _section_name(anchor)
    return bool(heading) and heading == _section_name(text) and heading != _section_name(host)


def by_election_district_redirect(header, text, title, anchor, method, *, hierarchy):
    """Reject the district host when the authored link names a dated election."""
    if method != "redirect" or anchor or name_key(header) != "by-election":
        return False
    event = _DATED_BY_ELECTION.fullmatch(name_key(title))
    return bool(event and _section_name(event[1]) == _section_name(text)
                and not _ELECTORAL_DISTRICTS.isdisjoint(hierarchy) and _ELECTIONS.isdisjoint(hierarchy))
