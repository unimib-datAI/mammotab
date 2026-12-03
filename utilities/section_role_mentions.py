"""Use the cell's role to distinguish a section topic from its host article."""

import re

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import split_link


MUNICIPAL_VENUE_STATUS = "municipal_venue"
BASKETBALL_GUARD_STATUS = "basketball_guard"
BASKETBALL_POSITION_TYPE = "Q1148974"
_CZECH_MUNICIPALITY = "Q5153359"
_MUNICIPAL_PART = "Q61089180"
_AMUSEMENT_PARK = "Q194195"
_PARK_TYPES = {_AMUSEMENT_PARK, "Q740326"}
_FILM = "Q11424"
_ALBUM_TYPES = {"Q217199", "Q4176708", "Q482994", "Q208569", "Q29652773"}
_FILM_QUALIFIER = re.compile(r" \((?:[0-9]{4} )?film\)\Z")
_SOUNDTRACK_SECTIONS = {"soundtrack", "music", "sountrack"}
_POSITION_HEADERS = {"pos", "pos.", "position"}


def municipal_venue_item(header, text, link, item, *, label_candidates, label, types, territories, municipal_parts):
    """Resolve a named park inside the linked municipality from its own archived claims."""
    title, anchor = split_link(link)
    if (name_key(header) != "destination" or not title or name_key(anchor) != "sights"
            or not text or _CZECH_MUNICIPALITY not in types(item)):
        return ""
    def primary_matches(value):
        return {candidate for candidate in label_candidates(value) if name_key(label(candidate)) == name_key(value)}

    exact = primary_matches(text)
    if exact:
        if len(exact) != 1:
            return ""
        candidate, = exact
        if candidate != item and not _PARK_TYPES.isdisjoint(types(candidate)) and tuple(territories(candidate)) == (item,):
            return candidate
        return ""

    suffix = " amusement park"
    visible = name_key(text)
    if not visible.endswith(suffix):
        return ""
    exact = primary_matches(f"Park {visible.removesuffix(suffix)}")
    if len(exact) != 1:
        return ""
    candidate, = exact
    if candidate == item or _AMUSEMENT_PARK not in types(candidate):
        return ""
    parts = {part for part in set(territories(candidate)).intersection(municipal_parts(item))
             if _MUNICIPAL_PART in types(part) and tuple(territories(part)) == (item,)}
    return candidate if len(parts) == 1 else ""


def soundtrack_album_uses_film_link(header, text, link, item, *, types):
    """Recognize an explicit soundtrack album linked to a film's soundtrack section."""
    if name_key(header) not in {"film", "album", "soundtrack"}:
        return False
    title, fragment = split_link(link)
    section = name_key(fragment)
    if not title or section not in _SOUNDTRACK_SECTIONS:
        return False
    film_title = _FILM_QUALIFIER.sub("", name_key(title))
    visible = name_key(text)
    album = f"{film_title} soundtrack album"
    if not film_title or not (visible == album or section == "music" and visible.endswith(f" {album}")):
        return False
    kinds = types(item)
    return _FILM in kinds and _ALBUM_TYPES.isdisjoint(kinds)


def basketball_guard_item(header, text, link, *, exact_sitelinks, section_redirect, types, sports):
    """Keep the exact guard item when its authored title redirects to a positions section."""
    if name_key(header) not in _POSITION_HEADERS or text.strip() != "G":
        return ""
    title, anchor = split_link(link)
    if title != "Guard (basketball)" or anchor or section_redirect(title) != ("Basketball positions", "Guards"):
        return ""
    candidates = exact_sitelinks(title)
    if len(candidates) != 1:
        return ""
    item, = candidates
    return item if "Q1781513" in types(item) and tuple(sports(item)) == ("Q5372",) else ""


def basketball_guard_headings(header):
    """Find a position heading above table-wide group labels."""
    for row in reversed(header):
        roles = tuple(map(name_key, row))
        if _POSITION_HEADERS.intersection(roles):
            return roles
        if len(roles) < 2 or not roles[0] or len(set(roles)) != 1:
            break
    return ()
