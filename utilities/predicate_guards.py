"""Conservative English CPA exclusions for role conflicts in linked columns.

Apply these to the winners of a distinct-pair vote. Abstention leaves no target
for that ordered column pair. Never promote a runner-up property.
"""

import re


_PROPERTIES = frozenset({"P19", "P20", "P47", "P461", "P530", "P1346"})
_MAYOR = re.compile(r"\b(?:mayors?|mayoral election)\b")
_MUNICIPALITY = {"cities", "city", "municipality", "city/municipality", "commune name", "capital"}
_BIRTH = re.compile(r"\b(?:birth|born|birthplace)\b")
_DEATH = re.compile(r"\b(?:death|died|deceased)\b")
_RESIDENCE = {"residence", "state of residence", "district home", "city or district represented",
              "hometown", "home town", "constituency"}
_PLACE = re.compile(r"\d+(?:st|nd|rd|th)")
_RANKED_TEAM = re.compile(r"\d+(?:st|nd|rd|th) team")
_SEASON_RANK = re.compile(r"season['’]s no\. \d+")
_GROUP_MEMBER = re.compile(r"country \d+")
_MATCH_SIDE = re.compile(r"(?:team|time) ([12])")
_RESULT_PAIRS = (
    {"winner", "runner-up"}, {"winners", "runners-up"}, {"champion", "runner-up"},
    {"men's winner", "women's winner"}, {"man", "woman"},
)
_COUNTRY = {"country", "nationality", "nation"}
_DIRECT = {"title", "redirect", "redirect_title"}


def _norm(value):
    return " ".join(value.casefold().split())


def _parallel_countries(a, b, roles):
    """Recognize independent country roles in rankings, grouped lists and fixtures."""
    if a == b == "country of birth" and "population" in roles:
        return True
    if {a, b} == {"largest producer", "second largest producer"}:
        return True
    if {a, b} == {"nat.", "ctry."} and {"athlete(s)", "meeting"} <= roles:
        return True
    if a in _COUNTRY and b in _COUNTRY:
        if any(pair <= roles for pair in _RESULT_PAIRS):
            return True
        if {"year", "2nd", "3rd"} <= roles:
            return True
    if {a, b} == {"men's winner", "women's winner"} and roles & _COUNTRY:
        return True
    if a != b and _GROUP_MEMBER.fullmatch(a) and _GROUP_MEMBER.fullmatch(b):
        return {"group", "country 1", "country 2", "country 3"} <= roles
    if {"host", "1st", "2nd", "3rd"} <= roles:
        if a != b and all(x == "host" or _PLACE.fullmatch(x) for x in (a, b)):
            return True
    if a == b == "team" and "score" in roles or {a, b} == {"team", "opponent"}:
        return True
    if {"team 1", "team 2", "score"} <= roles:
        left, right = _MATCH_SIDE.fullmatch(a), _MATCH_SIDE.fullmatch(b)
        return bool(left and right and left[1] != right[1])
    return False


def _mixed_opponents(table, subject, target):
    """Require actual wins and losses with direct entity evidence on both sides."""
    wins, losses = set(), set()
    states = table.get("link_status")
    for i, (row, items) in enumerate(zip(table.get("text", ()), table.get("entity", ()))):
        if i < len(table["header"]):
            continue
        if states and any(states[i][j] not in _DIRECT for j in (subject, target)):
            continue
        event, opponent = items[subject], items[target]
        if not (event and opponent and event.startswith("Q") and opponent.startswith("Q")):
            continue
        result = _norm(row[subject])
        if result in {"win", "won", "w"}:
            wins.add(event)
        elif result in {"loss", "lost", "l"}:
            losses.add(event)
    return bool(wins and losses and wins.isdisjoint(losses))


def predicate_conflict(table, left, right, property_id, *, wiki=None):
    """Return a reason for abstention, or None when the evidence is inconclusive."""
    if property_id not in _PROPERTIES or (wiki or (table.get("source") or {}).get("wiki")) != "enwiki":
        return None
    header = table.get("header")
    if not header or left == right or min(left, right) < 0 or any(max(left, right) >= len(r) for r in header):
        return None
    # Compare roles within the same level. A trailing section label may span
    # the entire table and hide the original headings at the previous level.
    pairs = [(_norm(row[left]), _norm(row[right])) for row in header]
    if property_id in {"P19", "P20"}:
        targets = {b for _, b in pairs}
        if property_id == "P19" and not any(_BIRTH.search(b) for b in targets):
            if targets & {"district home", "state of residence"}:
                return "residence_as_birthplace"
            if any(_MAYOR.search(a) and b in _MUNICIPALITY for a, b in pairs):
                return "municipality_as_birthplace"
        if property_id == "P20" and targets & _RESIDENCE and not any(_DEATH.search(b) for b in targets):
            return "residence_as_death_place"
        return None

    for level, (a, b) in enumerate(pairs):
        if not a or not b:
            continue
        if property_id == "P47" and a != b and _RANKED_TEAM.fullmatch(a) and _RANKED_TEAM.fullmatch(b):
            return "team_rank_as_border"
        if property_id == "P461" and {a, b} == {"best film", "best director"}:
            return "parallel_award_categories"
        if property_id == "P530":
            if a != b and _SEASON_RANK.fullmatch(a) and _SEASON_RANK.fullmatch(b):
                if ("nation", "nation") in pairs[level + 1:]:
                    return "parallel_country_roles"
            if _parallel_countries(a, b, {_norm(x) for x in header[level]}):
                return "parallel_country_roles"
        if property_id == "P1346" and a in {"result", "outcome"} and b == "opponent":
            if _mixed_opponents(table, left, right):
                return "mixed_match_outcomes"
    return None


def filter_predicates(table, properties, *, wiki=None):
    """Filter the ordered pair map once, before writing both targets and answers."""
    return {(a, b): prop for (a, b), prop in properties.items()
            if predicate_conflict(table, a, b, prop, wiki=wiki) is None}
