"""Use previously linked party abbreviations to interpret election color cells."""

from collections import defaultdict
import re

from utilities.template_link_repairs import party_color_title
from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import split_link, title_key


ELECTION_PARTY_STATUS = "row_party_color"
POLITICAL_PARTY = "Q7278"
_ELECTION = re.compile(r"([0-9]{4}) .+ general election")
_RESULT = re.compile(r"([0-9]{4}) result")
_PARTY_CODE = re.compile(r"[A-Z]{2,5}")


def _party_columns(header, source_title):
    election = _ELECTION.fullmatch(name_key(source_title))
    if not header or not election:
        return None
    roles = tuple(map(name_key, header[-1]))
    if roles.count("party") != 1 or not {"constituency", "votes"} <= set(roles):
        return None
    party = roles.index("party")
    if not party or f"{election[1]} winning party" not in {name_key(row[party]) for row in header[:-1]}:
        return None
    previous = _RESULT.fullmatch(roles[party - 1])
    return (party - 1, party) if previous and previous[1] < election[1] else None


def election_party_mentions(header, source_title, text_rows, links, *, canonical_party):
    """Return color cells whose alias and canonical political party are corroborated."""
    columns = _party_columns(header, source_title)
    if columns is None:
        return {}
    previous, party = columns
    observed = defaultdict(set)
    for row, row_links in zip(text_rows, links):
        label = row[previous].strip()
        link = row_links[previous]
        if not link or not _PARTY_CODE.fullmatch(label):
            continue
        title, section = split_link(link)
        if title and not section and "#" not in link and ":" not in link:
            if item := canonical_party(title):
                observed[label].add(item)

    mentions = {}
    for i, (row, row_links) in enumerate(zip(text_rows, links)):
        label = row[party].strip()
        if label not in observed or len(observed[label]) != 1:
            continue
        argument = party_color_title(row_links[party])
        initials = "".join(word[0] for word in argument.partition(" (")[0].split())
        if label == initials and (item := canonical_party(title_key(argument))) and observed[label] == {item}:
            mentions[i, party] = item
    return mentions
