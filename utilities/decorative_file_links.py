"""Recognize sized illustration links beside explicitly named entities."""

import re

from utilities.wikimedia_snapshots import split_link


FILE_HEADINGS = {"college", "college (with arms and scarf colours)", "home city", "locale", "religious group"}
FILE_INTRO = re.compile(
    r"\[\[\s*(?ai:file|image)\s*:\s*[^\s\[\]{}<>|][^\[\]{}<>|]*\|\s*"
    r"(?ai:(?:[0-9]+(?:x[0-9]+)?|x[0-9]+)px)\s*\]\]"
)


def may_have_decorative_file(raw):
    """Prefilter raw wikitext at cell or page scope before interpreting markup."""
    return FILE_INTRO.search(raw) is not None


def decoration_columns(headers):
    return {column for column, heading in enumerate(headers)
            if " ".join(heading.casefold().split()) in FILE_HEADINGS}


def decorated_article_link(links):
    """Return the sole article link alongside size-only embedded files."""
    if len(links) < 2:
        return None
    remaining = [link for link in links if not FILE_INTRO.fullmatch(link.string)]
    if len(remaining) != 1:
        return None
    link, = remaining
    title, fragment = split_link(link.target)
    if title and ":" not in title and not fragment and not link.target.lstrip().startswith(":"):
        return link
    return None
