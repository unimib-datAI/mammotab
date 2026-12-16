"""Keep row, column and header coordinates aligned across pipeline stages."""

from collections import Counter
import re

from utilities.column_classifier import ColumnClassifier
from utilities.wikidata_index import entity_number
from utilities.wikimedia_snapshots import split_link, title_key


EMPTY = {"", "-", "None"}
EXCLUDED = {"IMAGE", "HELP_PAGE", "WIKI_PROJ_PAGE"}
MATRICES = ("text", "link", "cell_types", "entity", "types", "link_status")
SCORE_HEADERS = {"score", "result", "final score", "aggregate score"}
SCORE_TEXT = re.compile(r"[0-9]{1,3}\s*[-–—:]\s*[0-9]{1,3}\Z")
MATCH_SIDE_HEADER = re.compile(r"(?:h/a(?:/n)?|home/away(?:/neutral)?|venue(?:h/a|\(h/a\)))")
MATCH_SIDE_TEXT = re.compile(r"(?:[han]|\([han]\)|home|away|neutral)", re.IGNORECASE)
MATCH_OPPONENT_HEADERS = {"opponent", "opponents", "versus"}
MATCH_RESULT_HEADER = re.compile(r"(?:results?|scores?)\b")
SECTION_ANCHOR = re.compile(r"(?<!&)#")
PERFORMANCE_HEADERS = {"competition", "event", "grand tour", "grand tours", "monument", "race", "tournament"}
EDITION_YEAR = re.compile(r"(?<![0-9])(?:18|19|20)[0-9]{2}(?![0-9])")
PERFORMANCE_RESULT = re.compile(
    r"(?:[0-9]{1,3}(?:st|nd|rd|th)?|[1-9][0-9]?R|R[1-9][0-9]?|Q[1-9]|QF|SF|F|W|RR|DNF|DNS|DQ|DSQ|DNP|RET|WD|W/O)\Z",
    re.IGNORECASE,
)
CALENDAR_YEAR = re.compile(r"[1-9][0-9]{3}")
JOINED_DIVISION = re.compile(r"joined (division [ivx]+)")
CALENDAR_YEAR_TYPES = {"Q3186692", "Q577"}  # calendar year, year
CREATIVE_ARTS_EMMY_EDITION = re.compile(r"[1-9][0-9]*(?:st|nd|rd|th) Primetime Creative Arts Emmy Awards")
AWARD_CEREMONY = "Q4504495"
MISSING_YEAR = {"", "-", "—", "−", "n/a", "none"}
PRESIDENTIAL_ELECTION = re.compile(r"\bpresidential election\b", re.IGNORECASE)
CAMPAIGN_LINK = re.compile(r"\b(?:campaign|presidential election)\b", re.IGNORECASE)


def body(table, field):
    return table[field][len(table.get("header", [])):]


def link_counts(matrix):
    return [sum(bool(value) for value in values) for values in zip(*matrix)]


def is_identifier_column(values):
    populated = [value.strip() for value in values if value.strip() not in EMPTY]
    return bool(populated) and all(entity_number(value) is not None for value in populated)


def rebuild_cells(table):
    table["cells"] = [
        [value for pair in zip(row, link_row) for value in pair]
        for row, link_row in zip(table["text"], table["link"])
    ]


def project_table(table, rows, columns):
    """Select coordinates once for every table field that uses them."""
    projected = table.copy()
    header = table.get("header", [])
    projected["header"] = [
        [header[row][column] for column in columns] for row in rows if row < len(header)
    ]
    if "section_years" in table:
        years = table["section_years"]
        projected["section_years"] = [years[i-len(header)] for i in rows if i >= len(header)]
        if "section_year_links" in table:
            valid = set(projected["section_years"])
            projected["section_year_links"] = {y: link for y, link in table["section_year_links"].items() if y in valid}
    if "row_header_overrides" in table:
        overrides = table["row_header_overrides"]
        body_rows = (str(i-len(header)) for i in rows if i >= len(header))
        projected["row_header_overrides"] = {
            str(k): [overrides[r][j] for j in columns]
            for k, r in enumerate(body_rows) if r in overrides
        }
    for field in MATRICES:
        if field in table:
            projected[field] = [[table[field][row][column] for column in columns] for row in rows]
    if "tags" in table:
        original_tags = table["tags"]
        tags = {key: value for key, value in original_tags.items() if not str(key).isdigit()}
        for new_column, old_column in enumerate(columns):
            value = original_tags.get(str(old_column), original_tags.get(old_column))
            if value is not None:
                tags[str(new_column)] = value
        projected["tags"] = tags
    rebuild_cells(projected)
    counts = link_counts(body(projected, "link"))
    maximum = max(counts, default=0)
    projected["target_col"] = [column for column, count in enumerate(counts)
                               if count and count == maximum]
    return projected


def year_type_evidence(header, text, links, items, types):
    """Exclude annual-event links from the type evidence of a literal Year column."""
    role = " ".join(header.casefold().split())
    division = JOINED_DIVISION.fullmatch(role)
    if role != "year" and not division:
        return types
    years = [value.strip() for value in text if value.strip().casefold() not in MISSING_YEAR]
    if not years or any(not CALENDAR_YEAR.fullmatch(value) for value in years):
        return types
    event_rows = [row for row, kinds in enumerate(types) if kinds and CALENDAR_YEAR_TYPES.isdisjoint(kinds)]
    event_items = {items[row] for row in event_rows}
    if (role == "year" and len(event_items) >= 2 and len({text[row].strip() for row in event_rows}) >= 2
            and all(AWARD_CEREMONY in types[row] for row in event_rows)
            and all(not anchor and CREATIVE_ARTS_EMMY_EDITION.fullmatch(title)
                    for title, anchor in (split_link(links[row]) for row in event_rows))):
        return tuple(kinds if CALENDAR_YEAR_TYPES.intersection(kinds) else () for kinds in types)
    if len(event_items) < 3:
        return types
    for row in event_rows:
        year = text[row].strip()
        title = title_key(links[row], link=True)
        if division:
            title = title.casefold()
            if not (title.startswith(f"{year} ") and f" {division[1]} " in title and title.endswith(" season")):
                return types
        elif not (title.startswith(f"{year} ") or title.endswith(f" ({year})")):
            return types
    return tuple(kinds if CALENDAR_YEAR_TYPES.intersection(kinds) else () for kinds in types)


def _match_side_columns(header):
    columns = set()
    for row in header:
        roles = [" ".join(title.casefold().split()) for title in row]
        columns.update(column for column, role in enumerate(roles)
                       if MATCH_SIDE_HEADER.fullmatch(role.replace(" ", "")))
        result = any(MATCH_RESULT_HEADER.match(role) or role in SCORE_HEADERS for role in roles)
        teams = (MATCH_OPPONENT_HEADERS.intersection(roles) or {"home", "away"}.issubset(roles)
                 or {"match", "team"}.issubset(roles))
        if result and teams:
            columns.update(column for column, role in enumerate(roles) if role == "venue")
    return columns


def remove_result_navigation(table):
    """Keep displayed scores, placements and match sides as literal values."""
    headers = table["header"]
    text = table["text"]
    if not text:
        return table
    titles = headers[-1] if headers else text[0]
    score_columns = [column for column, title in enumerate(titles)
                     if headers and title.strip().casefold() in SCORE_HEADERS]
    side_columns = _match_side_columns(headers or [titles])
    years = []
    if any(title.strip().casefold() in PERFORMANCE_HEADERS for title in titles):
        years = [column for column, title in enumerate(titles) if EDITION_YEAR.fullmatch(title.strip())]
        if len({titles[column].strip() for column in years}) < 3:
            years = []
    if not score_columns and not side_columns and not years:
        return table
    links = table["link"].copy()
    changed = False
    for row in range(len(headers) or 1, len(text)):
        result = [column for column in score_columns
                  if SCORE_TEXT.fullmatch(text[row][column].strip())
                  and SECTION_ANCHOR.search(links[row][column])]
        result.extend(column for column in side_columns if links[row][column]
                      and MATCH_SIDE_TEXT.fullmatch(text[row][column].strip()))
        result.extend(column for column in years if PERFORMANCE_RESULT.fullmatch(text[row][column].strip())
                      and EDITION_YEAR.search(links[row][column].replace("_", " ")))
        if result:
            links[row] = links[row].copy()
            for column in result:
                links[row][column] = ""
            changed = True
    if not changed:
        return table
    return project_table({**table, "link": links}, range(len(links)), range(len(titles)))


def remove_campaign_navigation(table):
    """Drop repeated campaign buttons from unheaded election layouts."""
    source = table.get("source", {})
    if (table["header"] or not table["text"] or source.get("wiki") != "enwiki"
            or not PRESIDENTIAL_ELECTION.search(source.get("title", ""))):
        return table
    kept = []
    for row, (values, links) in enumerate(zip(table["text"], table["link"])):
        if all(value.strip().casefold() == "campaign" for value in values):
            targets = {split_link(link) for link in links if link}
            article_titles = {title for title, _ in targets if title}
            if len(article_titles) >= 3 and sum(
                    bool(CAMPAIGN_LINK.search(f"{title} {fragment}")) for title, fragment in targets) >= 2:
                continue
        kept.append(row)
    if len(kept) == len(table["text"]):
        return table
    projected = project_table(table, kept, range(len(table["text"][0])))
    if kept:
        classify_columns(projected, "en")
    return projected


def refresh_column_text(table):
    table["col_by_row"] = {
        str(i): list(values) for i, values in enumerate(zip(*body(table, "text")))
    }


def classify_columns(table, language):
    refresh_column_text(table)
    frequencies = {str(i): dict(Counter(values))
                   for i, values in enumerate(zip(*body(table, "cell_types")))}
    table["cell_types_dict"] = frequencies
    table["tags"] = ColumnClassifier(table["col_by_row"], frequencies, language).get_columns_tags()


def is_repeated_text_row(values, links):
    """Distinguish repeated text from separate entities with the same label."""
    if len(values) <= 1 or len(set(values)) != 1:
        return False
    article_titles = {title_key(link, link=True) for link in links if link}
    article_titles.discard("")
    return len(article_titles) <= 1


def filter_table(table, language, min_links=3):
    """Apply the dataset cleaning rules, then classify the retained columns."""
    return _filter_table(table, language, min_links)


# The 2026-11-01 English snapshot has three reviewed exceptions to the
# constant-column and repeated-row rules. Require the original layout as
# well as the table identifier before changing either decision.
_PRESIDENT_LISTS = {"enwiki-17810191-1": 6, "enwiki-17814648-1": 12}
_MANITOBA_MERGERS = "enwiki-44160701-1"


def filter_with_repair(name, table, language, min_links=3):
    """Opt in to verified structural repairs on extracted source tables."""
    if (language != "en" or (name not in _PRESIDENT_LISTS and name != _MANITOBA_MERGERS)
            or len(table["header"]) != 1):
        return filter_table(table, language, min_links)

    heading = [" ".join(value.split()) for value in table["header"][0]]
    text, links = body(table, "text"), body(table, "link")
    if (name in _PRESIDENT_LISTS and len(text) == _PRESIDENT_LISTS[name]
            and heading and heading[0] in ("№", "")
            and heading[1:] == ["Name", "Term of office", "Term of office", "Political party", "Legislature"]
            and all(row[4] == "DC" and split_link(targets[4]) == ("Christian Democracy (Italy)", "")
                    for row, targets in zip(text, links, strict=True))):
        # A party affiliation is still informative when all terms have the same party.
        return _filter_table(table, language, min_links, constant_column=4)

    if (name == _MANITOBA_MERGERS and len(text) == 47 and len(heading) == 9
            and heading[:4] == ["New rural municipality", "Merging rural municipality(s)",
                                "Merging town(s)", "Merging village(s)"]):
        # The town or village establishing the merger is in a sparse column
        # removed by projection. Check its link while the source still has it.
        rows = set()
        for i, (row, targets) in enumerate(zip(text, links, strict=True), 1):
            if (row[0] and row[0] == row[1] and targets[0] == targets[1]
                    and split_link(targets[0]) == (f"Rural Municipality of {row[0]}", "")
                    and any(row[j] and split_link(targets[j]) == (f"{row[j]}, Manitoba", "")
                            for j in (2, 3))):
                rows.add(i)
        if rows:
            return _filter_table(table, language, min_links, repeated_rows=rows)
    return filter_table(table, language, min_links)


def _filter_table(table, language, min_links, *, constant_column=None, repeated_rows=()):
    table = remove_result_navigation(table)
    text = body(table, "text")
    if not text:
        return None
    headers = table.get("header", [])
    columns = []
    for column, values in enumerate(zip(*text)):
        stripped = [value.strip() for value in values]
        if EXCLUDED.intersection(stripped) or any(row[column] in EXCLUDED for row in headers):
            continue
        if ((column != constant_column and len(set(stripped)) == 1)
                or 2 * sum(value in EMPTY for value in stripped) > len(stripped)):
            continue
        if is_identifier_column(stripped):
            continue
        columns.append(column)
    if not columns:
        return None
    rows = list(range(len(headers)))
    for row_index, row in enumerate(text, len(headers)):
        values = [row[column].strip() for column in columns]
        if 2 * sum(value in EMPTY for value in values) > len(values):
            continue
        links = table["link"][row_index]
        if row_index not in repeated_rows and is_repeated_text_row(values, (links[column] for column in columns)):
            continue
        if sum(not links[column] and "total" in value.casefold() for column, value in zip(columns, values)) >= 2:
            continue
        rows.append(row_index)
    filtered = project_table(table, rows, columns)
    if max(link_counts(body(filtered, "link")), default=0) < min_links:
        return None
    classify_columns(filtered, language)
    return filtered
