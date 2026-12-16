"""Conservative post-annotation gate for the November 2026 English export."""

from collections import Counter
import hashlib
import re

from utilities.markup_recovery import has_residual_markup
from utilities.wikimedia_snapshots import split_link


_QID = re.compile(r"Q[1-9][0-9]{0,17}").fullmatch
_LAYOUT = re.compile(
    r"\b(?:rowspan|colspan|scope|class|style|width|height|valign|align|bgcolor|data-sort-value|"
    r"nowrap|border|cellspacing|cellpadding)\s*=",
    re.IGNORECASE,
)


def has_layout_markup(text):
    """Detect leaked table attributes and nested tables in displayed values."""
    return ("=" in text and _LAYOUT.search(text) is not None) or ("{|" in text and "|}" in text)


def exclusion_reason(table, min_items=3):
    """Report one primary reason. Never modify labels to satisfy the gate."""
    if min_items < 1:
        raise ValueError("A positive item threshold is required")
    offset = len(table["header"])
    caption = table.get("caption") or ""
    if has_residual_markup(caption):
        return "markup"
    layout = has_layout_markup(caption)
    for row in table["text"]:
        for value in row:
            if has_residual_markup(value):
                return "markup"
            if not layout and ("=" in value or "{|" in value):
                layout = has_layout_markup(value)
    if layout:
        return "layout"
    # Count assignments in one body column. NIL, absences and header cells
    # do not provide evidence for linking a table to Wikidata.
    matrix = table["entity"][offset:]
    if not matrix or not matrix[0]:
        return "no_items"
    counts = [0] * len(matrix[0])
    for row in matrix:
        if len(row) != len(counts):
            raise ValueError("Ragged entity matrix")
        for j, value in enumerate(row):
            if value and _QID(value):
                counts[j] += 1
    maximum = max(counts)
    if maximum == 0:
        return "no_items"
    if maximum < min_items:
        return "too_few_items"
    return None


def check_conflicts(table, conflicts):
    """An abstention cannot silently become a hard NIL in a later pass."""
    if not conflicts:
        return
    for items, links in zip(table["entity"], table["link"], strict=True):
        if "NIL" in items:
            for item, link in zip(items, links, strict=True):
                if item == "NIL" and split_link(link)[0] in conflicts:
                    raise ValueError(f"Unresolved snapshot conflict exported as NIL: {link!r}")


class ReleaseQuality:
    def __init__(self, min_items, conflicts):
        self.min_items = min_items
        self.conflicts = frozenset(conflicts)
        self.excluded = Counter()
        self.kept = 0

    def select(self, annotated):
        for name, table in annotated:
            check_conflicts(table, self.conflicts)
            reason = exclusion_reason(table, self.min_items)
            if reason:
                self.excluded[reason] += 1
            else:
                self.kept += 1
                yield name, table

    def summary(self):
        digest = hashlib.sha256("".join(f"{t}\n" for t in sorted(self.conflicts)).encode()).hexdigest()
        return dict(profile="enwiki-20261101", min_qids_per_body_column=self.min_items,
                    require_one_qualifying_column=True, nil_counts_toward_threshold=False,
                    title_conflicts=len(self.conflicts), normalized_conflicts_sha256=digest,
                    kept=self.kept, excluded_after_annotation=dict(self.excluded))
