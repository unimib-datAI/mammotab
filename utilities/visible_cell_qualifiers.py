"""Preserve displayed abbreviations and links qualified by biographical dates."""

import re


ABBREVIATION_TEMPLATES = {"abbr", "abbreviation"}
ABBREVIATION_MARKUP = re.compile(r"\{\{[\s_]*(?:template\s*:[\s_]*)?abbr(?:eviation)?[\s_]*\|", re.IGNORECASE)
BIRTH_DEATH_MARKUP = re.compile(r"\bbirth\s*(?:[-–—]|&[a-z#0-9]+;)\s*death\b", re.IGNORECASE)
BIRTH_DEATH_HEADER = re.compile(r"name\s*\(\s*birth\s*[-–—]\s*death\s*\)", re.IGNORECASE)
LINE_BREAK = r"<br\s*/?>"
LIFE_DATE_SUFFIX = re.compile(
    rf"\s*{LINE_BREAK}\s*\(\s*(?:"
    r"(?P<birth>[0-9]{4})\s*[-–—]\s*(?P<death>[0-9]{4})"
    r"|\{\{\s*born in\s*\|\s*(?:1\s*=\s*)?(?P<born>[0-9]{4})\s*\}\}"
    rf")\s*\)\s*(?:{LINE_BREAK}\s*(?:''(?:1st|2nd) term''\s*(?:{LINE_BREAK}\s*)?)?)?",
    re.IGNORECASE,
)


def has_abbreviation_template(raw):
    return bool(ABBREVIATION_MARKUP.search(raw))


def abbreviation_text(template):
    """Return the visible parameter of an Abbr or Abbreviation template."""
    argument = template.get_arg("1")
    return argument.value if argument is not None else None


def has_birth_death_header_markup(raw):
    return bool(BIRTH_DEATH_MARKUP.search(raw))


def is_birth_death_header(text):
    return bool(BIRTH_DEATH_HEADER.fullmatch(text.strip()))


def biographical_link(cell):
    """Return the single article link with a separate birth-year or lifespan qualifier."""
    if "<br" not in cell.string.lower() or len(cell.wikilinks) != 1:
        return ""
    link, = cell.wikilinks
    start, end = link.span
    opening = cell.string[:start].strip()
    closing = cell.string[end:].strip()
    if opening not in {"", "''", "'''", "'''''"} or not closing.startswith(opening):
        return ""
    dates = LIFE_DATE_SUFFIX.fullmatch(closing[len(opening):])
    if not dates:
        return ""
    birth = int(dates["birth"] or dates["born"])
    death = dates["death"]
    if not birth or (death and birth >= int(death)):
        return ""
    target = link.target.strip()
    if not target or "#" in target or ":" in target or not link.plain_text().strip():
        return ""
    return target.replace(" ", "_")
