"""Recover explicitly corroborated venues and cities in season tables."""

from collections import defaultdict
import re

from utilities.tables import body
from utilities.wikimedia_snapshots import title_key


VENUE_STATUS = "row_p115"
CITY_STATUS = "row_p131"
CLUB_HEADERS = {"club", "team"}
VENUE_HEADERS = {"stadium", "ground", "home ground", "home venue"}
CITY_HEADERS = {"city", "home city", "home city/borough", "location"}
SEASON_TITLE = re.compile(r"([12][0-9]{3})(?:[-–—]([0-9]{2}|[12][0-9]{3}))?\s+([^()]+)")
COMPETITION_NAME = re.compile(r"\b(?:league|liga|ligue|serie|tippeligaen|division|divisão|premiership|süper lig|eliteserien)\b",
                              re.IGNORECASE)
ADDITIONAL_YEAR = re.compile(r"\b[12][0-9]{3}\b")


def _is_single_season(title):
    match = SEASON_TITLE.fullmatch(title)
    if not match:
        return False
    start, end, competition = match.groups()
    if not COMPETITION_NAME.search(competition) or ADDITIONAL_YEAR.search(competition):
        return False
    if end is None:
        return True
    following = int(start) + 1
    return int(end) == (following % 100 if len(end) == 2 else following)


def _unlinked(column, links, entities, statuses):
    return not links[column] and not entities[column] and statuses[column] == "unlinked"


def _has_independent_anchor(anchors, club, item):
    return ({source_item for _, source_item in anchors} == {item}
            and any(source_club and source_club != club for source_club, _ in anchors))


def infer_venue_mentions(table, entity_rows, status_rows, *, canonical_item, home_venues, territories, direct_evidence):
    """Yield body-cell annotations supported by the season table and Wikidata."""
    source = table.get("source") or {}
    if not _is_single_season(source.get("title") or "") or not table.get("header"):
        return
    headings = [" ".join(label.casefold().split()) for label in table["header"][-1]]
    roles = [[column for column, heading in enumerate(headings) if heading in names]
             for names in (CLUB_HEADERS, VENUE_HEADERS, CITY_HEADERS)]
    if any(len(columns) != 1 for columns in roles):
        return
    (club_col,), (venue_col,), (city_col,) = roles

    rows = list(zip(body(table, "text"), body(table, "link"), entity_rows, status_rows))
    anchors = defaultdict(set)
    clubs = []
    for text, links, entities, statuses in rows:
        club = entities[club_col] if links[club_col] and statuses[club_col] in direct_evidence else ""
        clubs.append(club)
        for column in (venue_col, city_col):
            if links[column]:
                # Unresolved or contextual links remain contrary evidence.
                item = entities[column] if statuses[column] in direct_evidence else ""
                anchors[column, title_key(text[column])].add((club, item))

    inferred = []
    for row, (club, (text, links, entities, statuses)) in enumerate(zip(clubs, rows)):
        venue_missing = _unlinked(venue_col, links, entities, statuses)
        city_missing = _unlinked(city_col, links, entities, statuses)
        if not club or not (venue_missing or city_missing):
            continue
        venue_title = title_key(text[venue_col])
        venue = canonical_item(venue_title) if venue_title else ""
        if not venue or home_venues(club) != (venue,):
            continue
        if venue_missing:
            if not _has_independent_anchor(anchors[venue_col, venue_title], club, venue):
                continue
            inferred.append((row, venue_col, venue, VENUE_STATUS))
        elif not (links[venue_col] and statuses[venue_col] in direct_evidence and entities[venue_col] == venue):
            continue

        if city_missing:
            city_title = title_key(text[city_col])
            city = canonical_item(city_title) if city_title else ""
            if (city and territories(venue) == (city,)
                    and _has_independent_anchor(anchors[city_col, city_title], club, city)):
                inferred.append((row, city_col, city, CITY_STATUS))
    yield from inferred
