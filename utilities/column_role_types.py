"""Use authored cell roles to keep navigation links from determining a column type."""

import re

from utilities.wikidata_index import entity_number, name_key
from utilities.wikimedia_snapshots import split_link


_ARTICLE_METHODS = {"title", "redirect", "redirect_title"}
_NAVIGATION_METHODS = {"title", "redirect"}
_TELEVISION_SEASONS = {"Q100269041", "Q3464665"}
_SEASON_EPISODE_NUMBER = re.compile(r"([1-9][0-9]*)x[1-9][0-9]*")
_NUMBERED_SEASON_TITLE = re.compile(r".+ \(season ([1-9][0-9]*)\)")
_EPISODE_LABEL = re.compile(r"episode ([1-9][0-9]*)")
_EPISODE_ANCHOR = re.compile(r"ep([1-9][0-9]*)")
_SNL_EPISODE = re.compile(r"([1-9][0-9]*) \(([1-9][0-9]*)\.[1-9][0-9]*\)")
_SNL_SEASON_TITLE = re.compile(r"saturday night live season ([1-9][0-9]*)")
_QUALIFICATION_EVENT = "Q2122052"
_GROUP_DURING_COMPETITION = "Q53945096"
_QUALIFICATION_TITLE = re.compile(r"\b(?:qualification|qualifying round|qualifiers)\b")
_GROUP_CODE = re.compile(r"[A-Z]|[1-9][0-9]*")
_BADMINTON_QUALIFICATION = re.compile(r"[0-9]{4} (thomas|uber) cup qualification")
_BADMINTON_QUALIFIER_TYPES = {_QUALIFICATION_EVENT, "Q57733494"}  # qualification event, badminton event
_THOMAS_CUP_ZONES = {
    "A": "american zone", "AS": "asian zone", "AM": "american zone", "AU": "australasian zone", "E": "european zone",
    "EU": "european zone",
}
_PRIMATE_CITY = "Q1422929"
_SETTLEMENT = "Q486972"


def _named_episode_links_to_season(row, column, number_column, season_column, link, kinds, method):
    if method not in _NAVIGATION_METHODS or not _TELEVISION_SEASONS.intersection(kinds):
        return False
    title, fragment = map(name_key, split_link(link))
    season = _NUMBERED_SEASON_TITLE.fullmatch(title)
    value = name_key(row[column])
    if snl := _SNL_EPISODE.fullmatch(value):
        edition = _SNL_SEASON_TITLE.fullmatch(title)
        return bool(edition and edition[1] == snl[2] and fragment == f"show{snl[1]}")
    if episode := _EPISODE_LABEL.fullmatch(value):
        return bool(season and fragment == f"ep{episode[1]}")
    if not any(char.isalpha() for char in value) or "season" in value.split() or value == title:
        return False
    number = _SEASON_EPISODE_NUMBER.fullmatch(name_key(row[number_column])) if number_column is not None else None
    if season and number and season[1] == number[1]:
        return True
    return bool(season_column is not None and _EPISODE_ANCHOR.fullmatch(fragment)
                and title == name_key(row[season_column]))


def _group_links_to_qualifier(value, link, kinds, method):
    if method not in _NAVIGATION_METHODS or _QUALIFICATION_EVENT not in kinds or _GROUP_DURING_COMPETITION in kinds:
        return False
    title, anchor = map(name_key, split_link(link))
    group = value.strip()
    if _GROUP_CODE.fullmatch(group) and anchor == f"group {group.casefold()}":
        return bool(_QUALIFICATION_TITLE.search(title) and not re.search(r"\bgroup [a-z0-9]+\b", title))
    cup = _BADMINTON_QUALIFICATION.fullmatch(title)
    if not cup or not _BADMINTON_QUALIFIER_TYPES.issubset(kinds):
        return False
    if cup[1] == "thomas":
        return anchor == _THOMAS_CUP_ZONES.get(group)
    return group in "ABCDE" and len(group) == 1 and anchor in _THOMAS_CUP_ZONES.values()


def _unique_heading(headings, name):
    indices = [index for index, value in enumerate(headings) if name_key(value) == name]
    return indices[0] if len(indices) == 1 else None


def navigation_type_evidence(headings, column, rows, links, types, statuses):
    """Keep authored article links while omitting mismatched navigation from CTA voting."""
    role = name_key(headings[column])
    if role == "episode":
        number = _unique_heading(headings, "#")
        season = _unique_heading(headings, "season")
        return tuple(() if _named_episode_links_to_season(row, column, number, season, link, kinds, method) else kinds
                     for row, link, kinds, method in zip(rows, links, types, statuses))
    if role == "group":
        return tuple(() if _group_links_to_qualifier(row[column], link, kinds, method) else kinds
                     for row, link, kinds, method in zip(rows, links, types, statuses))
    return types


def refine_repeated_location_type(heading, current, text, links, items, types, statuses, *, hierarchy):
    """Use a shared settlement class when repeated locations inflate a primate-city vote."""
    if current != _PRIMATE_CITY or name_key(heading) != "location":
        return None
    known = {}
    for value, link, item, kinds, method in zip(text, links, items, types, statuses):
        title, anchor = split_link(link)
        if (method not in _ARTICLE_METHODS or entity_number(item) is None or anchor
                or not title or name_key(value) != name_key(title)):
            return None
        if item not in known:
            known[item] = hierarchy(kinds)
        if _SETTLEMENT not in known[item]:
            return None
    if len(known) < 2 or all(_PRIMATE_CITY in choices for choices in known.values()):
        return None
    return _SETTLEMENT
