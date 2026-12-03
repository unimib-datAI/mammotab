"""Repair the narrow wiki-title spellings that can make a blue link look absent."""

from html import unescape
import re
import unicodedata
from urllib.parse import unquote

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import split_link, title_key


WIKI_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)
# This is the set stripped by MediaWiki's TitleParser. The joiner, BOM,
# and bidi isolates can be part of a title and must remain intact.
BIDI_MARK = re.compile(r"[\u200e\u200f\u202a-\u202e]")
ENCODED_BIDI_MARK = re.compile(r"%e2%80%(?:8[ef]|a[a-e])", re.IGNORECASE)
BIDI_REFERENCE = re.compile(r"(?:&|%26)(?:lrm|rlm|(?:#|%23)[xX]?[0-9A-Fa-f]+)(?:;|%3[bB])")
OKINA_TEMPLATE = re.compile(r"\{\{(?:[Oo]kina|[Ff]akau'a)\}\}")
OKINA = "ʻ"
OKINA_SPELLING = str.maketrans({"ʼ": OKINA, "'": OKINA, "\u0304": None})
PACIFIC_TITLE_SUFFIXES = (", hawaii", ", american samoa")


def _strip_reference(match):
    raw = match.group()
    return "" if BIDI_MARK.fullmatch(unescape(unquote(raw))) else raw


def _expand_okina(link):
    expanded = OKINA_TEMPLATE.sub(OKINA, link)
    # A partial expansion would leave an unverified template or parameter.
    return expanded if not any(mark in expanded for mark in "{}[]|<>") else link


def repair_wikilink(link, *, expand_okina=False):
    """Return a repaired link with its other title and fragment escapes intact."""
    uncommented = WIKI_COMMENT.sub("", link)
    if expand_okina and "{{" in uncommented:
        uncommented = _expand_okina(uncommented)
    repaired = ENCODED_BIDI_MARK.sub("", uncommented)
    repaired = BIDI_REFERENCE.sub(_strip_reference, repaired)
    repaired = BIDI_MARK.sub("", repaired)
    if repaired == link:
        return None
    title, fragment = split_link(repaired)
    source_title, source_fragment = split_link(uncommented)
    expected_title = title_key(BIDI_MARK.sub("", source_title))
    expected_fragment = unicodedata.normalize("NFC", " ".join(BIDI_MARK.sub("", source_fragment).split()))
    # Removing a mark must not turn a broken escape into a new separator.
    if (title and ":" not in title and (title, fragment) == (expected_title, expected_fragment)
            and not unescape(unquote(repaired)).lstrip("_ \t\r\n").startswith("::")):
        return repaired
    return None


def title_matches_repaired_text(link, visible, source, terminal, *, expand_okina=False):
    """Compare a display label with the page titles proven by a repair."""
    candidates = (source, terminal)
    if name_key(visible) in {name_key(title) for title in candidates}:
        return True
    if expand_okina and "{{" in link:
        uncommented = WIKI_COMMENT.sub("", link)
        if _expand_okina(uncommented) != uncommented:
            visible = _okina_spelling(visible)
            for title in candidates:
                spelling = _okina_spelling(title)
                if OKINA not in visible:
                    spelling = spelling.replace(OKINA, "")
                if visible == spelling:
                    return True
    return False


def _okina_spelling(value):
    key = name_key(unicodedata.normalize("NFD", value).translate(OKINA_SPELLING))
    suffix = next((suffix for suffix in PACIFIC_TITLE_SUFFIXES if key.endswith(suffix)), "")
    return key.removesuffix(suffix)
