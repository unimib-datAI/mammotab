"""Recover table context from the original grid, without treating it as CEA evidence."""

from collections import Counter
import hashlib
import json
import re

from utilities.tables import MATRICES, project_table, rebuild_cells


_YEAR = re.compile(r"(?:Singles from )?((?:18|19|20)[0-9]{2})(?: entries)?", re.I)
_PARTY = re.compile(
    r"\{\{\s*[Pp]arty name with colou?r\s*\|\s*[^{}|=\n]+?"
    r"(?:\|(?:shortname|abbrev|no_link|full|bold|dab|rowspan|colou?r)\s*=[^{}|\n]*)*\s*\}\}"
)


def _annual_sections(source, table):
    """Recognize repeated, strictly ordered, spanning annual subheadings."""
    headers = table["header"]
    if len(headers) != 2 or not _YEAR.fullmatch(headers[1][0].strip()):
        return None
    physical = source.cells(span=False)
    if len(physical) != len(table["text"]):
        return None
    groups = {}
    pattern = None
    for i, cells in enumerate(physical[1:], 1):
        if len(cells) != 1:
            continue
        cell = cells[0]
        # A regular data row can have just one newly authored cell when
        # neighbouring titles and names span several dates.
        if not cell.is_header and "colspan" not in cell.attrs:
            continue
        width = cell.attrs.get("colspan", "")
        if not (cell.is_header and len(width) <= 5 and width.isdecimal() and 1 < int(width) <= len(headers[0])):
            return None
        row = table["text"][i]
        label = row[0].strip()
        match = _YEAR.fullmatch(label)
        if (not match or match[1] not in cell.value or "rowspan" in cell.attrs
                or any(s.strip() != label for s in row[:int(width)]) or any(row[int(width):])):
            return None
        form = label.replace(match[1], "#")
        if pattern is not None and form != pattern:
            return None
        pattern = form
        groups[i] = (match[1], table["link"][i][0])
    years = [y for y, _ in groups.values()]
    if (1 not in groups or len(years) < 2 or len(set(years)) != len(years)
            or years not in (sorted(years), sorted(years, reverse=True))):
        return None
    return groups


def _party_roles(source, table):
    """Map old column slots to original headings when a party template spans two slots.

    The Lua template renders a colour swatch and a party name. Wikitextparser
    sees a single cell. Do not invent a link or party label from its argument.
    """
    header = table["header"][0]
    if len(table["header"]) != 1 or "Party" not in header or "party name with colo" not in source.string.lower():
        return None
    grid = source.cells()
    if not grid or len(grid) != len(table["text"]):
        return None
    slots = {i for i, cell in enumerate(grid[0][:-1])
             if cell is not None and grid[0][i+1] is not None and cell.span == grid[0][i+1].span
             and cell.attrs.get("colspan") == "2" and header[i:i+2] == ["Party", "Party"]}
    if not slots:
        return None
    roles = {}
    explicit = set()
    inherited = {}
    for i, row in enumerate(grid[1:], 1):
        offset = 0
        indexes = []
        for j in range(len(header)):
            # An inherited colour and name occupy two slots but have no
            # authored cell at all. The originating row supplies one slot.
            while inherited.get(j + offset, 0) >= i:
                offset += 2
            slot = j + offset
            indexes.append(slot)
            cell = row[j] if j < len(row) else None
            if (cell is None or slot not in slots or table["text"][i][j]
                    or not _PARTY.fullmatch(cell.value.strip())):
                continue
            offset += 1
            explicit.add(i)
            if span := re.search(r"\|rowspan\s*=\s*([1-9][0-9]{0,3})\s*(?=\||\}\})", cell.value):
                inherited[slot] = i + int(span[1]) - 1
        if not offset:
            continue
        if any(c >= len(header) and (table["text"][i][j] or table["link"][i][j])
               for j, c in enumerate(indexes)):
            continue
        roles[i] = tuple(c if c < len(header) else None for c in indexes)
    return (roles, explicit) if roles else None


def _signature(header, size):
    return hashlib.sha256(json.dumps([header, size], ensure_ascii=False).encode()).hexdigest()


def section_plan(source, raw, *, rows=None, columns=None):
    """Return a context update for the raw or a previously filtered source grid.

    Rows/columns refer to source indices retained by the original projection,
    including the headers. No matching by cell value is needed.
    """
    h = len(raw["header"])
    if h not in (1, 2):
        return None
    cols = list(range(len(raw["text"][0]))) if columns is None else list(columns)
    body = list(range(h, len(raw["text"]))) if rows is None else rows[h:]
    previous = [[row[j] for j in cols] for row in raw["header"]]
    if h == 2:
        groups = _annual_sections(source, raw)
        if not groups:
            return None
        labels = []
        links = {}
        boundaries = iter(groups.items())
        current = None
        next_group = next(boundaries)
        for r in body:
            while next_group and next_group[0] <= r:
                current = next_group[1]
                next_group = next(boundaries, None)
            year, link = current
            if link:
                links[year] = link
            labels.append("" if r in groups else year)
        if rows is not None and "" in labels:
            return None
        result = {"section_years": labels}
        if links:
            result["section_year_links"] = links
    else:
        evidence = _party_roles(source, raw)
        if not evidence:
            return None
        roles, explicit = evidence
        # The canonical heading follows the explicitly authored template.
        # Row-spanning continuations may have fewer physical source cells.
        choices = Counter(roles[r] for r in body if r in roles and r in explicit)
        if not choices:
            return None
        default = choices.most_common(1)[0][0]
        result = {}
        for field in ("text", "link", "cell_types"):
            original = raw[field][0]
            result[field] = [original[default[j]] if default[j] is not None else "" for j in cols]
        overrides = {}
        for i, r in enumerate(body):
            indexes = roles.get(r)
            if indexes == default:
                continue
            row = [indexes[j] if indexes else j for j in cols]
            titles = [raw["header"][0][j] if j is not None else "" for j in row]
            if any(title != result["text"][n] and raw["text"][r][cols[n]] for n, title in enumerate(titles)):
                overrides[str(i)] = titles
        if overrides:
            result["row_header_overrides"] = overrides
    result["layout"] = _signature(previous, len(body))
    return result


def apply_plan(table, plan):
    """Apply a verified header update in place. Body positions stay unchanged."""
    if not plan:
        return False
    h = len(table["header"])
    n = len(table["text"]) - h
    if (_signature(table["header"], n) != plan["layout"] or table["text"][:h] != table["header"]):
        raise ValueError("Section context does not match the table layout")
    if "section_years" in plan:
        if h != 2 or len(plan["section_years"]) != n:
            raise ValueError("Invalid annual context")
        table["section_years"] = list(plan["section_years"])
        if "section_year_links" in plan:
            table["section_year_links"] = dict(plan["section_year_links"])
        for field in MATRICES:
            if field in table:
                del table[field][1]
        table["header"] = table["text"][:1]
    else:
        if h != 1 or any(len(plan[field]) != len(table["header"][0]) for field in ("text", "link", "cell_types")):
            raise ValueError("Invalid party layout")
        for field in ("text", "link", "cell_types"):
            table[field][0] = list(plan[field])
        table["header"] = table["text"][:1]
        if "row_header_overrides" in plan:
            table["row_header_overrides"] = dict(plan["row_header_overrides"])
    if "cells" in table:
        rebuild_cells(table)
    return True


def recover_sections(source, table):
    """Restore English header context before filtering and annotation."""
    if apply_plan(table, section_plan(source, table)) and "section_years" in table:
        # The source separators are neither body records nor column headings.
        rows = [0] + [i for i, year in enumerate(table["section_years"], 1) if year]
        table = project_table(table, rows, range(len(table["header"][0])))
    return table
