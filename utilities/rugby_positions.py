"""Interpret role labels in links to the English Rugby league positions article."""

from utilities.wikidata_index import name_key


RUGBY_LEAGUE_POSITION = "Q2105663"
RUGBY_LEAGUE = "Q10962"
POSITION = "Q1781513"
POSITION_HEADERS = {"pos", "pos.", "position", "playing position"}

# The heading and the visible name or position code must agree. Some archives
# link from stand-off to the broader Halfback section, which cannot identify it.
POSITION_LABELS = {
    "fullback": {"fullback", "full-back", "full back", "fb"},
    "winger": {"wing", "winger", "wg", "w"},
    "centre": {"centre", "center", "ce", "c", "cen"},
    "stand-off": {"stand-off", "stand off", "five-eighth", "five eighth", "fe", "so"},
    "scrum-half": {"scrum half", "scrum-half", "halfback", "half back", "hb", "sh"},
    "prop": {"prop", "prop forward", "pr"},
    "hooker": {"hooker", "hk"},
    "second row": {"second row", "second-row", "second-row forward", "second row forward", "sr"},
    "loose forward": {"lock", "loose forward", "loose-forward", "lock forward", "lk", "lf"},
}
KNOWN_LABELS = set().union(*POSITION_LABELS.values())
POSITION_SECTIONS = {
    "fullback": "fullback",
    "wing": "winger",
    "winger": "winger",
    "centre": "centre",
    "stand-off": "stand-off",
    "stand-off / five-eighth": "stand-off",
    "scrum half": "scrum-half",
    "scrum-half / half-back": "scrum-half",
    "prop": "prop",
    "prop forward": "prop",
    "hooker": "hooker",
    "second-row": "second row",
    "second-row forward": "second row",
    "loose forward / lock forward": "loose forward",
}


def position_label(text, header, anchor):
    if name_key(header) not in POSITION_HEADERS:
        return None
    name = POSITION_SECTIONS.get(name_key(anchor))
    visible = name_key(text)
    if name and visible in KNOWN_LABELS:
        return name if visible in POSITION_LABELS[name] else ""
    return None
