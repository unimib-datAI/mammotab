"""Expand verified English Wikipedia title templates that render one literal mark."""

from dataclasses import dataclass
import re

from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import title_key


_DASH = ("–", "-")
_SPACED_DASH = (" – ", " - ")
_TITLE_MARKS = {
    "ndash": _DASH,
    "endash": _DASH,
    "en-dash": _DASH,
    "snd": _SPACED_DASH,
    "spaced ndash": _SPACED_DASH,
    "softsign": ("ʹ", "'", "’"),
    "wg-apos": ("ʻ", "ʽ", "'", "’"),
    "hamza": ("ʼ", "'", "’"),
    "ayin": ("ʽ", "'", "’"),
}
_LITERAL_TEMPLATE = re.compile(r"\{\{[ \t]*([A-Za-z][a-z _-]*?)[ \t]*\}\}")
_ADDRESS_RANGE = re.compile(r"(.+) ([0-9]+) *(–) *([0-9]+)")
_OTHER_MARKUP = frozenset("{}[]<>|:#%&")


@dataclass(frozen=True)
class TitleTemplateExpansion:
    link: str
    _equivalent_titles: tuple[str, ...]
    _omitted_mark_title: str

    def matches_visible(self, visible, *, qualifier=""):
        """Check the titles with the mark rendered or omitted by the extractor."""
        key = name_key(visible)
        spellings = (*self._equivalent_titles, self._omitted_mark_title)
        return bool(key) and any(key in (name_key(title), name_key(title.removesuffix(qualifier))) for title in spellings)

    def matches_terminal(self, terminal, *, qualifier=""):
        """Check redirects for equivalence without deleting the rendered mark."""
        return any(terminal in (title, title.removesuffix(qualifier)) for title in self._equivalent_titles)

    def partial_address(self, primary_label):
        """Detect a label that names just one endpoint of the expanded range."""
        address = _ADDRESS_RANGE.fullmatch(self.link)
        if address is None:
            return False
        prefix, first, _, last = address.groups()
        dash = address.start(3)
        if self.link[:dash] + "-" + self.link[dash + 1:] not in self._equivalent_titles:
            return False
        return name_key(primary_label) in {name_key(f"{prefix} {number}") for number in (first, last)}


def expand_title_template(link):
    """Return one verified no-argument expansion in an otherwise literal title."""
    template = _LITERAL_TEMPLATE.search(link)
    if template is None:
        return None
    name = template.group(1).replace("_", " ").lower()
    marks = _TITLE_MARKS.get(name)
    if marks is None:
        return None
    before, after = link[:template.start()], link[template.end():]
    if _OTHER_MARKUP.intersection(before + after):
        return None
    titles = tuple(title_key(before + mark + after) for mark in marks)
    return TitleTemplateExpansion(titles[0], titles, title_key(before + after))
