"""Keep row, column and header coordinates aligned across pipeline stages."""

from collections import Counter

from utilities.column_classifier import ColumnClassifier
from utilities.wikidata_index import entity_number


EMPTY = {"", "-", "None"}
EXCLUDED = {"IMAGE", "HELP_PAGE", "WIKI_PROJ_PAGE"}
MATRICES = ("text", "link", "cell_types", "entity", "types", "link_status")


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


def filter_table(table, language, min_links=3):
    """Apply the dataset cleaning rules, then classify the retained columns."""
    text = body(table, "text")
    if not text:
        return None
    headers = table.get("header", [])
    columns = []
    for column, values in enumerate(zip(*text)):
        stripped = [value.strip() for value in values]
        if EXCLUDED.intersection(stripped) or any(row[column] in EXCLUDED for row in headers):
            continue
        if len(set(stripped)) == 1 or 2 * sum(value in EMPTY for value in stripped) >= len(stripped):
            continue
        if is_identifier_column(stripped):
            continue
        columns.append(column)
    if not columns:
        return None
    rows = list(range(len(headers)))
    for row_index, row in enumerate(text, len(headers)):
        values = [row[column].strip() for column in columns]
        if 2 * sum(value in EMPTY for value in values) >= len(values):
            continue
        if len(values) > 1 and len(set(values)) == 1:
            continue
        if sum("total" in value.casefold() for value in values) >= 2:
            continue
        rows.append(row_index)
    filtered = project_table(table, rows, columns)
    if max(link_counts(body(filtered, "link")), default=0) < min_links:
        return None
    classify_columns(filtered, language)
    return filtered
