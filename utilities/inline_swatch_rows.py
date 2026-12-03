"""Reparse a table when the page parser has dropped two authored cells."""

import re

import wikitextparser as wtp


# Restrict the proof to ordinary piped links and literal arguments. Escaped
# separators, nested markup, and extra attributes need the regular parser.
PLAIN = r"[^][|{}<>&%\\\r\n]+"
LINK = rf"\[\[{PLAIN}\|{PLAIN}\]\]"
SWATCH = r'style="background:\{\{party color\|' + PLAIN + r'\}\};"[ \t]*\|'
ROW = re.compile(
    rf"^\|[ \t]+(?P<place>{LINK})[ \t]*\|\|[ \t]*{SWATCH}[ \t]*\|\|[ \t]*(?P<previous>{LINK})[ \t]*\n"
    rf"\|[ \t]*{SWATCH}[ \t]*\n"
    rf"\|[ \t]*(?P<current>{LINK})[ \t]*$",
    re.MULTILINE,
)
COLSPAN = re.compile(r"[1-9][0-9]?")


def _relative_cells(row, table_start):
    return tuple((start - table_start, end - table_start) for start, end in (cell.span for cell in row))


def _empty_swatch_and_link(swatch, link, authored_link):
    title = authored_link[2:-2].split("|", 1)[0]
    return (not swatch.value.strip() and swatch.attrs == {"style": "background:{{party color|" + title + "}};"}
            and link.value.strip() == authored_link)


def reparse_inline_swatch_rows(source):
    """Return a locally parsed Table after proving exactly two cells were lost in each affected row."""
    markup = source.string
    if "||" not in markup or "background:{{party color|" not in markup:
        return None
    candidates = {match.start(): match for match in ROW.finditer(markup)}
    if len(candidates) < 2:
        return None

    before = source.cells(span=False)
    if not before or not before[0] or not all(
        cell.is_header and cell.attrs.get("scope") == "col" for cell in before[0]
    ):
        return None
    widths = [cell.attrs.get("colspan", "1") for cell in before[0]]
    if not all(COLSPAN.fullmatch(value) for value in widths):
        return None
    header_width = sum(map(int, widths))
    start = source.span[0]
    affected = {}
    for row_index, cells in enumerate(before):
        if not cells:
            continue
        # A visible, parsed first cell must start on this very physical line.
        first = cells[0]
        position = first.span[0] - start
        if markup[position:position + 1] == "\n":
            position += 1
        match = candidates.get(position)
        if match is None:
            continue
        if (first.is_header or first.string.lstrip("\n| \t").rstrip(" \t") != match["place"]
                or len(cells) + 2 != header_width):
            return None
        affected[row_index] = match
    if len(affected) != len(candidates):
        return None

    parsed = wtp.parse(markup).tables
    if len(parsed) != 1 or parsed[0].string != markup:
        return None
    isolated, = parsed
    after = isolated.cells(span=False)
    if len(before) != len(after):
        return None
    for row_index, (old, new) in enumerate(zip(before, after)):
        old_spans = _relative_cells(old, start)
        new_spans = _relative_cells(new, isolated.span[0])
        match = affected.get(row_index)
        if match is None:
            if old_spans != new_spans:
                return None
        elif (len(new) != header_width or old_spans != new_spans[:1] + new_spans[3:]
              or not _empty_swatch_and_link(new[1], new[2], match["previous"])
              or not _empty_swatch_and_link(new[3], new[4], match["current"])):
            return None
    return isolated
