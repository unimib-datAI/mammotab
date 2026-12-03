"""Recover a cell value when its first wiki-link pipe was parsed as an attribute."""

from utilities.decorative_file_links import FILE_INTRO, decorated_article_link


def recover_cell_value(value, source_cell):
    if source_cell is None or ']]' not in value or value.lstrip().startswith('[['):
        return value
    raw = source_cell.string.lstrip()
    if raw.startswith(('||', '!!')):
        content = raw[2:].strip()
    elif raw.startswith(('|', '!')):
        content = raw[1:].strip()
    else:
        return value
    links = source_cell.wikilinks
    if not links:
        return value
    first = links[0].string
    begin = content.find(first)
    if begin < 0:
        return value
    prefix = content[:begin]
    if prefix and (not prefix[-1].isspace() or not all(
            char.isalnum() or char.isspace() or char in "-–—.,'’/" for char in prefix)):
        return value
    separator = first.find('|')
    if separator < 0 or value.strip() != content[begin + separator + 1:].strip():
        return value

    # A size-only file beside a sole article link does not contribute to
    # the displayed cell label. Retain the article link itself.
    if not prefix and FILE_INTRO.fullmatch(first) and (link := decorated_article_link(links)):
        if content[len(first):].strip() == link.string:
            return link.string
    return content
