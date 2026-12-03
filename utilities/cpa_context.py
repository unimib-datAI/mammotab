"""Recognize headings that contradict certain CPA properties in English Wikipedia."""

import re

from utilities.wikidata_index import entity_number, name_key


BIRTH = re.compile(r"\b(?:birth|born|birthplace)\b")
HOMETOWN_OR_CONSTITUENCY = re.compile(r"\b(?:hometown|home town|represented|constituenc(?:y|ies))\b")
CAPITAL = re.compile(r"\bcapital\b")
VISIT_DESTINATION = re.compile(r"\b(?:visited|destinations?)\b")
OWNERSHIP = re.compile(
    r"\b(?:owns?|owned|owners?|ownership|proprietors?|transfers?|purchases?|sales?|acquisitions?)\b"
)
VENUE_LOCATION_HEADINGS = {"city", "town", "home city"}
VENUE_HEADINGS = {"stadium", "stadium name", "venue", "arena"}
MATCH_OPPONENT_HEADINGS = {"opponent", "opponents", "opposition"}
MATCH_RECORD_HEADINGS = {"match", "score", "result", "attendance", "crowd"}
VENUE_ROLE = re.compile(r"\b(?:tenant|tenants|home ground|home stadium|home venue)\b")
CLUB_HEADINGS = {"club", "team"}
COUNTRY_HEADINGS = {"country", "nation", "nationality"}
PARTICIPANT_HEADINGS = {"player", "players", "athlete", "athletes", "competitor", "competitors", "driver", "drivers"}
PLACEMENT = re.compile(
    r"(?:gold|silver|bronze)(?: (?:team |individual )?(?:medals?|troph(?:y|ies)))?"
    r"|champions?|winners?|runners?[ -]up"
    r"|(?:[1-9](?:st|nd|rd|th)|first|second|third|fourth|fifth)(?: place)?"
    r"|top nations|(?:team|group)(?: [a-z-]+)* medal(?:l)?ists"
)
NUMBERED_ROUND = re.compile(r"[1-9][0-9]?")
OPPOSING_TEAM = re.compile(r"team ([12])(?: ?/ ?(?:winner|loser))?")
FINAL_OPPONENT = re.compile(r"opponents?(?: in (?:the )?finals?)?")
EDITION_HEADINGS = {"year", "date", "tournament", "championship", "competition", "season", "event"}
PHASE_HEADINGS = {"round", "stage", "progress"}
MATCH_HEADINGS = {"m", "match"}
DISCIPLINARY_HEADINGS = {"tournament", "player", "time", "referee", "final score"}
OLYMPIC_MEDAL_SUMMARY = re.compile(r"chronological summary of the [0-9]{4} (?:summer|winter) olympics")
GOLD_MEDALIST = re.compile(r"gold medall?ist(?:s|\(s\))?")
MEDALIST_DETAIL = {"competitor", "competitors", "competitor(s)", "medalist", "medalists", "medalist(s)",
                   "medallist", "medallists", "medallist(s)"}
INCUMBENT_HEADINGS = {"incumbent", "previous incumbent"}
ELECTION_SEAT = re.compile(r"(?:18|19|20)[0-9]{2} seat")
WINNING_PERIODS = {"years won", "winning seasons"}
RUNNER_UP_PERIODS = {"years runners-up", "runner-up seasons", "runners-up seasons"}
CEREMONY_DATE_HEADINGS = {"date of ceremony", "ceremony date"}
HOST_HEADINGS = {"host", "hosts", "host(s)"}
OUTCOME_HEADINGS = {"result", "outcome", "w/l", "w-l", "win/loss"}
WIN_OUTCOMES = {"w", "win", "won", "winner"}
LOSS_OUTCOMES = {"l", "loss", "lost", "runner-up", "runner up", "runner–up", "defeat"}
OTHER_COMPETITORS = {"player", "athlete", "team", "partner", "challenger", "winner", "loser",
                     "runner-up", "home", "away"}


def contradicts_property(property_id, header, subject, target):
    """Use explicit column roles to veto a conflicting property with a factual majority."""
    if property_id not in {"P19", "P36", "P102", "P127", "P155", "P161", "P179", "P527", "P530", "P1830",
                           "P3450", "P3967"} or not header:
        return False
    columns = [tuple(" ".join(value.casefold().split()) for value in column if value.strip())
               for column in zip(*header)]
    if max(subject, target) >= len(columns):
        return False
    target_titles = columns[target]
    if not target_titles:
        return False
    target_role = target_titles[-1]
    heading_path = " ".join(target_titles)
    if property_id == "P19":
        return bool(HOMETOWN_OR_CONSTITUENCY.search(target_role) and not BIRTH.search(heading_path))
    if property_id == "P36":
        return bool(VISIT_DESTINATION.search(target_role) and not CAPITAL.search(heading_path))
    if property_id == "P102":
        return ((target_role == "party" and _is_opposite_election_party(columns, subject, target))
                or _is_prior_seat_party(columns, subject, target))
    if property_id in {"P127", "P1830"}:
        return _describes_venue_location(property_id, columns, subject, target)
    subject_role = columns[subject][-1] if columns[subject] else ""
    if property_id == "P155":
        return (subject_role in WINNING_PERIODS and target_role in RUNNER_UP_PERIODS
                or subject_role in RUNNER_UP_PERIODS and target_role in WINNING_PERIODS)
    if property_id == "P161":
        return (subject > 0 and target == subject + 1 and subject_role == "television show(s) or film series"
                and target_role in HOST_HEADINGS and bool(columns[subject - 1])
                and columns[subject - 1][-1] == "podcast")
    if property_id == "P179":
        return (subject_role in CEREMONY_DATE_HEADINGS and target_role == "award"
                and any(titles and titles[-1] == "category" for titles in columns))
    if property_id == "P3450":
        # A separate season column identifies the edition in the same row.
        return (subject_role in PHASE_HEADINGS and target_role == "competition"
                and any(titles and titles[-1] == "season" for titles in columns))
    if property_id in {"P527", "P3967"}:
        # A match reference, score and phase are separate roles in a disciplinary log.
        roles = {titles[-1] for titles in columns if titles}
        if subject_role not in PHASE_HEADINGS or not MATCH_HEADINGS & roles or not DISCIPLINARY_HEADINGS <= roles:
            return False
        return target_role == "final score" if property_id == "P527" else target_role in MATCH_HEADINGS
    if _is_competition_result(columns, subject, target):
        return True
    if not columns[subject] or columns[subject][-1] not in COUNTRY_HEADINGS or target_role not in COUNTRY_HEADINGS:
        return False
    subject_players = _adjacent_participants(columns, subject)
    target_players = _adjacent_participants(columns, target)
    return bool(subject_players and target_players and len(subject_players | target_players) > 1)


def is_person_page(index, title):
    """Verify the person whose biography or career statistics are tabulated."""
    if not title:
        return False
    title = title.removeprefix("Career statistics of ").removesuffix(" career statistics")
    items = index.title("enwiki", title)
    return len(items) == 1 and "Q5" in index.types(items[0])


def repeated_timeline_heading(header):
    """Recognize a timeline caption spread across one complete heading row."""
    if len(header) != 1 or len(header[0]) < 2:
        return False
    title = name_key(header[0][0])
    return title.startswith("timeline:") and all(name_key(value) == title for value in header[0])


def olympic_gold_medalist_pairs(header, source_title):
    """Find explicit Event and Gold medalist roles in an Olympics daily summary."""
    if not header or not OLYMPIC_MEDAL_SUMMARY.fullmatch(name_key(source_title)):
        return set()
    events, medalists = set(), set()
    for column, titles in enumerate(zip(*header)):
        roles = tuple(name_key(value) for value in titles if value.strip())
        if not roles:
            continue
        if roles[-1] == "event":
            events.add(column)
        elif GOLD_MEDALIST.fullmatch(roles[-1]) or (len(roles) >= 2 and roles[-1] in MEDALIST_DETAIL
                                                  and GOLD_MEDALIST.fullmatch(roles[-2])):
            medalists.add(column)
    return {(event, medalist) for event in events for medalist in medalists}


def contradicts_winner(header, text_rows, entity_rows, subject, target, *, source_is_person, predicates):
    """Recognize finals where the article subject wins some and loses others."""
    if not header or not text_rows or max(subject, target) >= len(header[-1]):
        return False
    roles = tuple(map(name_key, header[-1]))
    if (roles[subject] not in EDITION_HEADINGS or not FINAL_OPPONENT.fullmatch(roles[target])
            or not {"score", "score in the final"}.intersection(roles) or OTHER_COMPETITORS.intersection(roles)):
        return False
    outcomes = tuple(column for column, role in enumerate(roles) if role in OUTCOME_HEADINGS)
    if not outcomes:
        return False

    wins, losses = set(), set()
    for text, entities in zip(text_rows, entity_rows):
        pair = entities[subject], entities[target]
        if any(entity_number(item) is None for item in pair):
            continue
        values = {name_key(text[column]) for column in outcomes}
        win = bool(WIN_OUTCOMES & values)
        loss = bool(LOSS_OUTCOMES & values)
        if win and not loss:
            wins.add(pair)
        elif loss and not win:
            losses.add(pair)
    return (bool(wins) and len(losses) >= 2 and wins.isdisjoint(losses) and source_is_person()
            and all("P1346" not in predicates(*pair) for pair in wins)
            and sum("P1346" in predicates(*pair) for pair in losses) >= 2)


def _adjacent_participants(columns, country):
    return {col for col in (country - 1, country + 1)
            if 0 <= col < len(columns) and columns[col] and columns[col][-1] in PARTICIPANT_HEADINGS}


def _describes_venue_location(property_id, columns, subject, target):
    venue, locality = (subject, target) if property_id == "P127" else (target, subject)
    roles = [titles[-1] if titles else "" for titles in columns]
    if roles[venue] not in VENUE_HEADINGS or roles[locality] not in VENUE_LOCATION_HEADINGS:
        return False
    if any(OWNERSHIP.search(title) for titles in columns for title in titles):
        return False
    if property_id == "P127" and (roles[venue], roles[locality]) == ("stadium", "city"):
        return True
    return sum(role in CLUB_HEADINGS for role in roles) == 1


def contradicts_match_venue(property_id, header, subject, target):
    """Identify a venue recorded for one match rather than for a club."""
    if not header or property_id not in {"P115", "P127", "P466", "P1830"}:
        return False
    columns = [tuple(" ".join(value.casefold().split()) for value in column if value.strip())
               for column in zip(*header)]
    if max(subject, target) >= len(columns):
        return False
    opponent, venue = (subject, target) if property_id in {"P115", "P1830"} else (target, subject)
    roles = tuple(titles[-1] if titles else "" for titles in columns)
    if (roles[opponent] not in MATCH_OPPONENT_HEADINGS or roles[venue] not in VENUE_HEADINGS | {"ground"}
            or "date" not in roles):
        return False
    if any(OWNERSHIP.search(title) or VENUE_ROLE.search(title) for titles in columns for title in titles):
        return False
    return bool(MATCH_RECORD_HEADINGS.intersection(roles) or {"player", "position"}.issubset(roles))


def _is_opposite_election_party(columns, subject, target):
    roles = [titles[-1] if titles else "" for titles in columns]
    incumbents = [i for i, role in enumerate(roles) if role in INCUMBENT_HEADINGS]
    winners = [i for i, role in enumerate(roles) if role == "winner"]
    if len(incumbents) != 1 or len(winners) != 1:
        return False
    candidates = (incumbents[0], winners[0])
    if subject not in candidates or any(roles[i + 1:i + 2] != ["party"] for i in candidates):
        return False

    party_owner = target - 1
    while party_owner >= 0 and roles[party_owner] == "party":
        party_owner -= 1
    return party_owner in candidates and party_owner != subject


def _is_prior_seat_party(columns, subject, target):
    if not subject or target >= subject:
        return False
    candidate, affiliate, other_seat = columns[subject], columns[subject - 1], columns[target]
    if not candidate or not affiliate or not other_seat:
        return False
    return (candidate[-1] == "candidate" and affiliate[-1] == "affiliate" and candidate[0] == affiliate[0]
            and ELECTION_SEAT.fullmatch(candidate[0]) is not None
            and ELECTION_SEAT.fullmatch(other_seat[0]) is not None
            and other_seat[0] < candidate[0] and all(title == other_seat[0] for title in other_seat))


def _is_competition_result(columns, subject, target):
    roles = [titles[-1] if titles else "" for titles in columns]
    paired_roles = (roles[subject], roles[target])
    if all(PLACEMENT.fullmatch(role) for role in paired_roles):
        return True

    all_roles = set(roles)
    if {"team", "points"} <= all_roles and all_roles & {"pos", "pos.", "position"}:
        if all(NUMBERED_ROUND.fullmatch(role) for role in paired_roles):
            return True
    if {"race", "winner"} <= all_roles and set(paired_roles) == {"location", "nationality"}:
        return True
    if not any({"score", "final score"}.intersection(titles) for titles in columns):
        return False
    for left, right in zip(columns[subject], columns[target]):
        left_team = OPPOSING_TEAM.fullmatch(left)
        right_team = OPPOSING_TEAM.fullmatch(right)
        if left_team and right_team and left_team[1] != right_team[1]:
            return True
    return False
