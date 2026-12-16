"""Verify truncated cells against the same table parsed outside its article."""

import re

import wikitextparser as wtp


def has_residual_markup(value: str) -> bool:
    """Screen a single displayed value. A match alone does not establish damage."""
    return "{{" in value or "}}" in value or "[[" in value or "]]" in value


_SPAN = re.compile(r"""(colspan|rowspan)\s*=\s*(["']?)([2-9]|[1-9][0-9])\2(\s+\{\{n/a\}\})?""", re.I)


def _simple_row(row, width):
    return len(row) == width and all(
        cell is not None and not cell.is_header and not {"rowspan", "colspan"}.intersection(cell.attrs)
        for cell in row
    )


def align_missing_spans(values, cells):
    """Resolve a missing attribute pipe only when the exact blank slots are present.

    Both matrices come from the same parser. An explicit empty cell is not
    padding. Require a full header, an intact peer and no overlapping spans.
    """
    candidates = {}
    for i, row in enumerate(values[1:], 1):
        for j, value in enumerate(row):
            if value and value[0] in "cCrR" and (match := _SPAN.fullmatch(value)):
                if i in candidates:  # More than one possible shift in one row.
                    return
                candidates[i] = j, match
    if not candidates or len(cells) != len(values):
        return
    width = len(cells[0])
    if (not all(c is not None and c.is_header and not {"rowspan", "colspan"}.intersection(c.attrs) for c in cells[0])
            or any(len(row) != width for row in values)
            or not any(_simple_row(row, width) for i, row in enumerate(cells[1:], 1) if i not in candidates)):
        return
    for i, (j, match) in candidates.items():
        span = int(match[3])
        across = match[1].lower() == "colspan"
        stop = i + (1 if across else span)
        if stop > len(cells) or (across and j + span > width):
            continue
        if any(r in candidates for r in range(i + 1, stop)):
            continue
        missing = span - 1 if across else 1
        first = i if across else i + 1
        if ((not across and not _simple_row(cells[i], width))
                or not all(_simple_row(row[:-missing], width - missing)
                           and all(c is None for c in row[-missing:]) for row in cells[first:stop])):
            continue
        original = cells[i][j]
        if original is None or original.attrs or original.value.strip() != match[0]:
            continue
        replacement = "N/A" if match[4] else ""
        values[i][j] = replacement
        for r in range(first, stop):
            del values[r][-missing:], cells[r][-missing:]
            values[r][j:j] = [replacement] * missing
            cells[r][j:j] = [original] * missing


def split_reference_column(source, values, cells):
    """Recover a final reference column folded into its neighbor by noinclude tags."""
    if not values[0] or "<noinclude>!width" not in (values[0][-1] or "").lower():
        return

    def unwrap(string):
        return string.replace("<noinclude>", "").replace("</noinclude>", "")

    raw = unwrap(source.string)
    parsed = wtp.parse(raw).tables
    if len(parsed) != 1 or parsed[0].string != raw:
        return
    after = parsed[0].cells()
    if len(after) != len(cells) or len(values) != len(cells):
        return
    for i, (old, new) in enumerate(zip(cells, after)):
        if (len(new) != len(old) + 1 or any(c is None for c in old + new)
                or not old[-1].string.rstrip().endswith("</noinclude>")
                or any(unwrap(a.string) != b.string for a, b in zip(old[:-1], new[:-2]))
                or unwrap(old[-1].string) != new[-2].string + new[-1].string):
            return
        if i == 0:
            if not new[-1].is_header or not new[-1].value.strip().casefold().startswith("references"):
                return
        elif new[-1].value.strip() and not new[-1].value.lstrip().startswith("<ref"):
            return
    for row, old, new in zip(values, cells, after):
        row[-1:] = [cell.value.strip() for cell in new[-2:]]
        old[-1:] = new[-2:]


def _interior(cell, position):
    """Prove that a putative separator lies inside a complete markup construct."""
    for parts in (cell.templates, cell.wikilinks, cell.comments, cell.get_tags("ref"), cell.get_tags("noinclude")):
        if any(start < position < end for start, end in (part.span for part in parts)):
            return True
    return False


def reparse_truncated_table(source):
    """Recover article parser cuts, preserving every independently authored cell.

    The page parser can mistake a template parameter for the attribute separator,
    or a multiline citation for several extra cells. Compare character positions
    before row/column span expansion. Never stitch together unrelated cells.
    """
    markup = source.string
    parsed = wtp.parse(markup).tables
    # Nested tables can occur inside the source. Only consider the outer table
    # and require it to cover the original source exactly, including its end.
    if not parsed or parsed[0].string != markup:
        return None
    isolated = parsed[0]
    before, after = source.cells(span=False), isolated.cells(span=False)
    if len(before) != len(after):
        return None
    offset = source.span[0]
    restored = set()
    for old_row, new_row in zip(before, after):
        j = 0
        for old in old_row:
            start, end = (i - offset for i in old.span)
            while j < len(new_row) and new_row[j].span[1] <= start:
                j += 1
            if j == len(new_row):
                return None
            cell = new_row[j]
            left, right = cell.span
            if start < left or end > right:
                return None
            if start == left and end == right:
                if old.value == cell.value:
                    continue
                cut = end - len(old.value) - 1
                if cut < left or markup[cut] != "|" or not _interior(cell, cut):
                    return None
            elif ((start > left and not _interior(cell, start))
                  or (end < right and not _interior(cell, end))):
                return None
            restored.add(left)
    return (isolated, restored) if restored else None


_TEAM_TEMPLATES = {"vb", "vbw", "fh", "fhw", "hb", "hbw", "wp", "wpw", "bb", "3x3", "3x3w"}
_DISPLAY_ARGUMENT = {"lang": "2", "ipa": "1", "tooltip": "1", "small": "1",
                     "yes2": "1", "no2": "1", "some": "1", "center": "1", "isbn": "1"}


def recovered_text(template, name):
    """Keep literal source arguments of known templates without inventing links."""
    def argument(key):
        arg = template.get_arg(key)
        return arg.value.strip() if arg is not None else ""

    if name in _TEAM_TEMPLATES:
        code = argument("1")
        if len(template.arguments) == 1 and re.fullmatch("[A-Z]{3}", code):
            return code
    if name in _DISPLAY_ARGUMENT:
        value = argument(_DISPLAY_ARGUMENT[name])
        if value and not has_residual_markup(value) and "<" not in value and ">" not in value:
            return value
    if name == "composition bar":
        seats, total = argument("1"), argument("2")
        if seats.isdecimal() and total.isdecimal() and not argument("3"):
            return seats + "/" + total
    if name in {"cvt", "convert"}:
        number, unit = argument("1"), argument("2")
        if re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", number) and unit in {"km", "kph", "km/h"} and not argument("3"):
            return number + " " + unit
    return None
