"""Recognize contextual links whose display is a value instead of an entity name."""

import re

from utilities.tables import PERFORMANCE_RESULT
from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import split_link


OLYMPIC_EDITION = re.compile(r"[0-9]{4}\Z")
OLYMPIC_EVENT = re.compile(r".+ at the ([0-9]{4}) (?:Winter|Summer) Olympics [–—-] .+\Z")
OLYMPIC_RESULT = re.compile(r"(?:(?:dnf|dns|dsq)[0-9⁰¹²³⁴⁵⁶⁷⁸⁹]+|gold|silver|bronze|[-–—−])\Z")
ATHLETICS_RESULT_ROLES = ("year", "competition", "venue", "position", "notes")
_ATHLETICS_RESULT = {"dnf", "dns", "dq"}
_NO_POSITION = {"", "-", "–", "—", "−"}
_ATHLETICS = "Q542"
_SPORTING_EVENT = "Q16510064"
CYCLING_ROSTER_PREFIX = "list of teams and cyclists in the "
CYCLING_POSITION_HEADINGS = {"pos", "pos.", "position"}
_CYCLING_RESULT_CODE = re.compile(r"(otl|dns|dnf|dsq)[-–— ]([1-9][0-9]*|p)\Z")
_TOURNAMENT_HEADER_YEAR = re.compile(r"((?:18|19|20)[0-9]{2})(?:\s*[/–—-]\s*([0-9]{2}|[0-9]{4}))?\Z")
_TOURNAMENT_ZONE_RESULTS = {"po", "z1", "z2", "z3"}
_TOURNAMENT_MISSING_MARKS = {"-", "–", "—", "−"}
_TOURNAMENT_GROUP_ANCHOR = re.compile(r"(?:group (?:[a-z]|[1-9][0-9]?)|final group)\Z")
_TOURNAMENT_GROUP_RESULT = re.compile(r"(?:rr|[1-9][0-9]?r|r[1-9][0-9]?)\Z")
_CYCLING = "Q3609"
_CYCLING_RACE_TYPES = {"Q2912397", "Q866427"}
_CYCLING_RACE_RESULT = re.compile(r"(?:otl|dns|dnf|dsq|hd)[-–— ](?:[1-9][0-9]*|p)\Z")
_BADMINTON = "Q7291"
_BADMINTON_TOURNAMENT = "Q18608583"
_OLYMPIC_EDITION_TITLE = re.compile(r"((?:18|19|20)[0-9]{2} (?:summer|winter) olympics)\Z")
_MONTH = re.compile(r"january|february|march|april|may|june|july|august|september|october|november|december")
_WEEKDAY = re.compile(r"(?:[1-9]|[12][0-9]|3[01])(?:st|nd|rd|th) (?:mon|tue|wed|thu|fri|sat|sun)")
_OLYMPIC_CALENDAR_MARK = re.compile(r"●(?:\s*●)*")
SEASON_RESULT_ROLES = ("season", "round", "opponent", "result")
COMPETITION_PHASE_HEADINGS = {"progress", "round", "stage"}
_ESTABLISHED_COMPETITION_PHASE = re.compile(
    r"(?:group [a-z]|round of 16|top (?:16|32)|semifinals|quarterfinals|third place game)\Z"
)
_COMPETITION_PHASE = re.compile(
    r"(?:group stage|final|(?:first|second|third|fourth|fifth|preliminary) round|round of 32"
    r"|inter-zone play-off semifinal)\Z"
)
_INTER_ZONE_SEMIFINAL = re.compile(r"\binter-zone play-off semi[- ]?finals?\b")
_SPORTS_SEASON = "Q27020041"
_KNOCKOUT_STAGE = "Q28089258"
_UEFA_CHAMPIONSHIP_EDITION = "Q107540719"
_UEFA_EUROPEAN_CHAMPIONSHIP = "Q260858"
_ASIAN_CUP_WINNERS_CUP = "Q312249"
_AFF_CHAMPIONSHIP = "Q862567"
_AFF_EDITION = re.compile(r"([0-9]{4}) (?:aff championship|aff suzuki cup|asean football championship)")
_ASSOCIATION_FOOTBALL = "Q2736"
_OLYMPIC_EVENT_TYPES = {"Q18536594", "Q26132862"}
_OLYMPIC_FOOTBALL_HOST = re.compile(r"football at the [0-9]{4} summer olympics(?: [–—-] (?:men's|women's) tournament)?")
_OLYMPIC_FOOTBALL_KNOCKOUT = re.compile(
    r"football at the [0-9]{4} summer olympics [–—-] (?:men's|women's) tournament [–—-] knockout stage"
)
_OLYMPIC_MEDAL_PHASES = {"final": "gold medal match", "third place match": "bronze medal match"}
_FIFA_WORLD_CUP = "Q19317"
_FIFA_WORLD_CUP_EDITION = re.compile(r"[0-9]{4} fifa world cup")
_FIFA_ORDINAL_GROUP_STAGES = {"first group stage", "second group stage"}


def is_linked_non_entity_value(link, text, header, olympic_year):
    """Keep the source link but abstain when the cell names no linked entity."""
    visible = name_key(text)
    if header == "perpetrator" and visible == "unknown":
        return True
    if not olympic_year or header in {"year", "age"}:
        return False
    if not (PERFORMANCE_RESULT.fullmatch(visible) or OLYMPIC_RESULT.fullmatch(visible)):
        return False
    title, _ = split_link(link)
    event = OLYMPIC_EVENT.fullmatch(title)
    return bool(event and event[1] == olympic_year)


def is_linked_athletics_result(values, links, event, competition, *, types, sports, part_of, names):
    """Distinguish a result code from the named event linked beside it."""
    year, _, _, position, note = values
    result = name_key(note)
    if result not in _ATHLETICS_RESULT or name_key(position) not in _NO_POSITION | _ATHLETICS_RESULT:
        return False
    year = year.strip()
    competition_title, competition_fragment = split_link(links[1])
    event_title, event_fragment = split_link(links[4])
    if (not OLYMPIC_EDITION.fullmatch(year) or competition_fragment or event_fragment
            or competition_title != f"{year} World Championships in Athletics"):
        return False
    named_event = re.fullmatch(re.escape(competition_title) + r" [–—-] (.+)", event_title)
    return bool(named_event and name_key(named_event[1]) != result
                and _SPORTING_EVENT in types(event)
                and _ATHLETICS in sports(event) and _ATHLETICS in sports(competition)
                and competition in part_of(event)
                and all(name_key(name) != result for name in names(event)))


def is_linked_cycling_result(text, link, race):
    """Recognize a race status whose link points to the reported stage of that race."""
    result = _CYCLING_RESULT_CODE.fullmatch(name_key(text))
    if not result:
        return False
    title, anchor = split_link(link)
    if name_key(title) != race:
        return False
    code, stage = result.groups()
    if stage == "p":
        return code == "dns" and name_key(anchor) == "prologue"
    return name_key(anchor) == f"stage {stage}"


def tournament_result_columns(roles):
    """Find annual result columns in a tournament-by-year table."""
    if not roles or roles[0] != "tournament":
        return {}
    return _year_columns(roles)


def _year_columns(roles):
    years = {}
    for column, heading in enumerate(roles):
        match = _TOURNAMENT_HEADER_YEAR.fullmatch(heading)
        if not match:
            continue
        first, last = match.groups()
        if last:
            following = str(int(first) + 1)
            if not following.endswith(last):
                continue
            years[column] = (first, following)
        else:
            years[column] = (first,)
    return years if len({value[0] for value in years.values()}) >= 3 else {}


def annual_sport_result_columns(roles, content, links):
    """Find annual result grids, including header rows authored as table data."""
    headerless = not any(roles)
    if headerless and content:
        if name_key(content[0][0]) not in {"", "monument", "monuments", "team events", "tournament"}:
            return "", {}
        first = tuple(map(name_key, content[0]))
        if not any(links[0]):
            roles = first
        if (first[0] == "tournament" and len(content) > 1
                and name_key(content[1][0]) == "tournament"):
            years = _badminton_header_years(first, content[1], links[0], links[1])
            if years:
                return _BADMINTON, years
    if not roles:
        return "", {}
    if roles[0] in {"monument", "monuments"} or headerless and not roles[0]:
        return _CYCLING, _year_columns(roles)
    if (headerless and roles[0] == "tournament") or roles[0] == "team events":
        return _BADMINTON, _year_columns(roles)
    return "", {}


def _badminton_header_years(groups, seasons, group_links, season_links):
    years = _year_columns(tuple(map(name_key, seasons)))
    if not years:
        return {}
    for column, (group, annual) in enumerate(zip(group_links, season_links)):
        if group:
            title, anchor = split_link(group)
            if anchor or name_key(title) != groups[column]:
                return {}
        if annual:
            title, anchor = split_link(annual)
            if anchor or name_key(title) not in {f"{year} {groups[column]}" for year in years.get(column, ())}:
                return {}
    return years


def is_linked_annual_sport_result(text, link, years, sport, event, edition, *, types, sports):
    """Require a result code, matching edition year, and typed competition in the same row."""
    value = name_key(text)
    title, anchor = map(name_key, split_link(link))
    result = PERFORMANCE_RESULT.fullmatch(value) or value in _TOURNAMENT_MISSING_MARKS
    if sport == _CYCLING:
        if anchor or not (result or _CYCLING_RACE_RESULT.fullmatch(value)):
            return False
        if not any(title.startswith(f"{year} ") for year in years) or not _CYCLING_RACE_TYPES.intersection(types(event)):
            return False
    elif sport == _BADMINTON:
        if not (result or value in {"g", "s", "b"}):
            return False
        if not any(title.startswith((f"{year} ", f"badminton at the {year} ")) for year in years):
            return False
        if (_BADMINTON_TOURNAMENT not in types(event)
                or anchor and value not in {"g", "s", "b"} and not _TOURNAMENT_GROUP_ANCHOR.fullmatch(anchor)):
            return False
    else:
        return False
    return sport in sports(event) and sport in sports(edition)


def olympic_calendar_columns(headers, source_title):
    """Recognize the two date rows of an Olympic daily schedule."""
    if len(headers) < 2:
        return "", set()
    host = _OLYMPIC_EDITION_TITLE.fullmatch(name_key(source_title))
    if not host:
        return "", set()
    months, days = (tuple(map(name_key, row)) for row in headers[-2:])
    if months[0] != "date" or days[0] != "date":
        return "", set()
    calendar = {column for column, (month, day) in enumerate(zip(months, days))
                if _MONTH.fullmatch(month) and _WEEKDAY.fullmatch(day)}
    return (host[1], calendar) if len(calendar) >= 2 else ("", set())


def is_linked_olympic_calendar_mark(text, link, sport_link, host, *, belongs_to_sport=lambda: False):
    """Identify a schedule marker linking to the competition of that day's sport."""
    if not _OLYMPIC_CALENDAR_MARK.fullmatch(name_key(text)):
        return False
    title, _ = split_link(link)
    sport, sport_anchor = split_link(sport_link)
    if sport_anchor:
        return False
    title = name_key(title)
    sport = name_key(sport)
    return (sport.endswith(f" at the {host}") and
            (title == sport or title.startswith((f"{sport} – ", f"{sport} — ", f"{sport} - "))
             or f" at the {host} " in title and belongs_to_sport()))


def is_linked_tournament_result(text, link, event_link, years):
    """Recognize a result cell that links to an event article for the header year."""
    visible = name_key(text)
    if not (PERFORMANCE_RESULT.fullmatch(visible) or visible in _TOURNAMENT_ZONE_RESULTS | _TOURNAMENT_MISSING_MARKS):
        return False
    title, anchor = split_link(link)
    event, event_anchor = split_link(event_link)
    if not event or event_anchor:
        return False
    edition = name_key(title)
    if anchor and not (_TOURNAMENT_GROUP_RESULT.fullmatch(visible)
                       and _TOURNAMENT_GROUP_ANCHOR.fullmatch(name_key(anchor)) and "group" not in edition.split()):
        return False
    if visible in _TOURNAMENT_ZONE_RESULTS:
        return any(edition == f"{year} {name_key(event)}" for year in years)
    return any(edition.startswith(f"{year} ") for year in years)


def is_linked_round_of_season(text, link, season_link, item_types):
    """Use the separate season link to recognize a round pointing to that same season."""
    phase = name_key(text)
    if phase not in {"preliminary round", "first round"} or _SPORTS_SEASON not in item_types:
        return False
    title, anchor = split_link(link)
    season, season_anchor = split_link(season_link)
    return bool(title and season == title and not season_anchor and name_key(anchor) == phase)


def _phase_key(value):
    return (name_key(value).replace("semi-finals", "semifinals").replace("quarter-finals", "quarterfinals")
            .replace("third-place game", "third place game"))


def _inter_zone_phase_key(value):
    return _INTER_ZONE_SEMIFINAL.sub("inter-zone play-off semifinal", _phase_key(value))


def _phase_host_sports(title, host, *, types, sports, names, claims):
    kinds = types(host)
    if _SPORTS_SEASON in kinds:
        return sports(host)
    if _KNOCKOUT_STAGE in kinds:
        declared = sports(host)
        if declared or claims is None:
            return declared
        parents = tuple(claims(host, 361))
        if len(parents) == 1:
            parent, = parents
            parent_titles = {f"{name_key(name)} knockout stage" for name in names(parent)}
            if _SPORTS_SEASON in types(parent) and name_key(title) in parent_titles:
                return sports(parent)
        return ()
    if (_UEFA_CHAMPIONSHIP_EDITION in kinds and claims is not None
            and tuple(claims(host, 3450)) == (_UEFA_EUROPEAN_CHAMPIONSHIP,)):
        return sports(host)
    if (claims is not None and _OLYMPIC_EVENT_TYPES.intersection(kinds)
            and _OLYMPIC_FOOTBALL_HOST.fullmatch(name_key(title))):
        return (_ASSOCIATION_FOOTBALL,) if _ASSOCIATION_FOOTBALL in sports(host) else ()
    return ()


def _phase_host_names(title, host, *, types, names, claims, resolve, label):
    if (claims is not None and resolve is not None and label is not None and _SPORTS_SEASON in types(host)
            and _AFF_EDITION.fullmatch(name_key(title)) and tuple(claims(host, 3450)) == (_AFF_CHAMPIONSHIP,)):
        terminal, exists = resolve(title)
        primary = label(host)
        candidates = tuple(_AFF_EDITION.fullmatch(name_key(name)) for name in (title, terminal or "", primary))
        if exists and all(candidates) and len({match[1] for match in candidates}) == 1:
            return (title, terminal, primary)
    return (title, *names(host))


def is_linked_competition_phase(text, title, anchor, host, *, source_match, types, sports, names,
                                claims=None, resolve=None, label=None):
    """Recognize phase text that uses a broader sporting competition for navigation."""
    if not title or not anchor:
        return False
    phase_key = _inter_zone_phase_key if _INTER_ZONE_SEMIFINAL.fullmatch(_phase_key(text)) else _phase_key
    phase = phase_key(text)
    target_phase = phase_key(anchor)
    if claims is not None and (phase in _FIFA_ORDINAL_GROUP_STAGES or _OLYMPIC_MEDAL_PHASES.get(phase) == target_phase):
        if resolve is None or resolve(title) != (title, True) or _ASSOCIATION_FOOTBALL not in sports(host):
            return False
        if phase in _FIFA_ORDINAL_GROUP_STAGES:
            if (phase != target_phase or not _FIFA_WORLD_CUP_EDITION.fullmatch(name_key(title))
                    or _SPORTS_SEASON not in types(host) or tuple(claims(host, 3450)) != (_FIFA_WORLD_CUP,)):
                return False
        elif not _OLYMPIC_FOOTBALL_KNOCKOUT.fullmatch(name_key(title)) or _KNOCKOUT_STAGE not in types(host):
            return False
        host_sports = (_ASSOCIATION_FOOTBALL,)
    else:
        if not (_ESTABLISHED_COMPETITION_PHASE.fullmatch(phase)
                or claims is not None and _COMPETITION_PHASE.fullmatch(phase)):
            return False
        if (phase != target_phase
                and not (phase == "second round" and target_phase == "round of 16" and claims is not None
                         and tuple(claims(host, 3450)) == (_ASIAN_CUP_WINNERS_CUP,))):
            return False
        host_sports = _phase_host_sports(title, host, types=types, sports=sports, names=names, claims=claims)
    if not host_sports:
        return False
    subject, method = source_match()
    if method != "title" or len(subject) != 1 or not set(host_sports).intersection(sports(subject[0])):
        return False
    named_phase = re.compile(r"\bfinals?\b" if phase == "final" else rf"\b{re.escape(phase)}\b")
    host_names = _phase_host_names(title, host, types=types, names=names, claims=claims, resolve=resolve, label=label)
    return not any(named_phase.search(phase_key(name)) for name in host_names)
