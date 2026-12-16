"""Conservative identity checks for English biography rows and reviewed namesakes.

All decisions use the original rows. A corrected cell cannot provide evidence for
another correction in the same pass. Recompute statistics and column projections
after the pass. See corrections/identity_review.md for the source evidence.
"""

from dataclasses import dataclass
import re
import unicodedata

from utilities.wikimedia_snapshots import split_link


_BIRTH = {"born", "birth", "birth date", "date of birth", "birth date/place", "year of birth",
          "birth and death", "birth-death", "dob"}
_YEAR = re.compile(r"(?<!\d)(1\d{3}|20[012]\d)(?!\d)")
_DIRECT = {"title", "redirect", "redirect_title"}


@dataclass(frozen=True)
class _Review:
    label: str
    role: str
    old: str
    field: str
    evidence: tuple[str, ...]
    replacement: str = ""
    occupation: str = ""


# Page, role and a second field must all match. Row and column positions are
# deliberately excluded so reordering or a shifted table cannot retarget an edit.
_BOOKS = _Review("Rosalind Brett", "author", "Q7367221", "number",
                 tuple(f"# {n}" for n in (693, 731, 740, 760, 773, 783, 800, 815, 839, 856, 869, 877, 908, 952, 989)),
                 "Q15430473", "Q6625963")
_HOCKEY = _Review("Tim Lovell", "goal", "Q130425064", "team", ("Maine",))
_REVIEWS = {
    **dict.fromkeys(("42247433", "42247440", "42247451", "42247462", "42247471"), _BOOKS),
    "2039725": _Review("Tim Daniels", "artist", "Q7803401", "single", ("Easy Listenin'", "Sure Feels Good")),
    "2047545": _Review("Tim Daniels", "artist", "Q7803401", "single", ("Hold Me Like a Baby",)),
    "2469266": _Review("Bob Wickersham", "director", "Q139236508", "title",
                       ("Willoughby's Magic Hat", "Magic Strength", "Snap Happy Traps", "The Uncultured Vulture"),
                       "Q29363531", "Q2526255"),
    "14193443": _Review("Tang Sheng", "director", "Q130355940", "title",
                        ("The Flying Tiger", "The Furious Killer", "The Unscrupulous General")),
    "14298362": _Review("B. Narayan Rao", "director", "Q92800742", "title",
                        ("Thukkaram", "Bhooloka Rambai", "Saalivaahanan")),
    "16558283": _Review("Bill Barron", "artist", "Q4908051", "album",
                        ("Jazz Caper", "Variations in Blue", "The Next Plateau"), "Q861928", "Q12800682"),
    "19290261": _Review("Bill Barron", "artist", "Q4908051", "album", ("Higher Ground",), "Q861928", "Q12800682"),
    "24316025": _HOCKEY,
    "62503776": _HOCKEY,
    "40307615": _Review("Tim Lovell", "player", "Q130425064", "team", ("Maine",)),
    "17029934": _Review("Troy Smith", "player name", "Q3055549", "year", ("1999",), "Q7846963", "Q19204627"),
    "19451202": _Review("Dilip Ray", "director", "Q5276809", "title",
                        ("Amrita Kumbher Sandhaney", "Nilkantha", "Garmil"), "Q30604191", "Q2526255"),
    "11389280": _Review("Shigeru Ban", "name", "Q526725", "nihongo", ("播繁",), "Q11498752", "Q2305987"),
}
IDENTITY_PAGES = frozenset(_REVIEWS)


def _norm(s):
    return unicodedata.normalize("NFC", " ".join(s.split()))


def _year(s):
    match = _YEAR.search(s)
    return int(match[1]) if match else None


def _conflicting_context(headers, col, text, items, types, statuses, links, index):
    """Reject transfers contradicted by all exact donors for that person."""
    dates = [k for k, heading in enumerate(headers) if heading in _BIRTH]
    birth = dates[0] if len(dates) == 1 else None
    father = headers.index("father") if headers.count("father") == 1 else None
    if birth is None and father is None:
        return
    donors = {}
    for i, row in enumerate(items):
        if statuses[i][col] != "title" or "Q5" not in types[i][col]:
            continue
        name = _norm(text[i][col])
        if split_link(links[i][col]) == (name, ""):
            donors.setdefault((row[col], name), []).append(i)
    for i, row in enumerate(items):
        if statuses[i][col] != "column_repeat" or links[i][col] or "Q5" not in types[i][col]:
            continue
        qid = row[col]
        sources = donors.get((qid, _norm(text[i][col])))
        if not sources:
            continue
        if birth is not None:
            year = _year(text[i][birth])
            # Allow for approximate years and competing calendar conventions.
            if year and all((other := _year(text[d][birth])) and abs(year - other) > 10 for d in sources):
                yield i, col
                continue
        if father is not None and row[father].startswith("Q") and statuses[i][father] in _DIRECT:
            paternal = items[sources[0]][father]
            if (paternal.startswith("Q") and paternal != row[father]
                    and all(items[d][father] == paternal and statuses[d][father] in _DIRECT for d in sources)
                    and tuple(index._objects(qid, 22)) == (paternal,)):
                yield i, col


def _reviewed_rows(review, headers, text, items, types, statuses, links, page, table):
    if headers.count(review.role) != 1 or headers.count(review.field) != 1:
        return
    j, k = headers.index(review.role), headers.index(review.field)
    if page == "40307615" and _norm(table["header"][0][j]) != "1995-96*":
        return
    for i, row in enumerate(items):
        if (row[j] != review.old or "Q5" not in types[i][j] or _norm(text[i][j]) != review.label
                or _norm(text[i][k]) not in review.evidence):
            continue
        if page == "11389280" and not any(h in _BIRTH and _year(text[i][c]) == 1938 for c, h in enumerate(headers)):
            continue
        if page == "17029934" and not {"WR", "Eagles"}.issubset(text[i]):
            continue
        if ((statuses[i][j] == "title" and split_link(links[i][j]) == (review.label, ""))
                or (statuses[i][j] == "column_repeat" and not links[i][j])):
            yield i, j


def _apply(table, index, items, types, statuses, *, transfers):
    source = table.get("source", {})
    if source.get("wiki") != "enwiki" or not table.get("header"):
        return []
    page = str(source.get("page_id", ""))
    review = _REVIEWS.get(page)
    if not review and not transfers:
        return []
    headers = [_norm(s).casefold() for s in table["header"][-1]]
    h = len(table["header"])
    text, links = table["text"][h:], table["link"][h:]
    edits = {}
    if transfers and headers.count("name") == 1:
        for key in _conflicting_context(headers, headers.index("name"), text, items, types, statuses, links, index):
            edits[key] = ""
    if review:
        for key in _reviewed_rows(review, headers, text, items, types, statuses, links, page, table):
            qid = review.replacement
            # A missing replacement in a different snapshot is an abstention.
            if qid and ("Q5" not in index.types(qid) or review.occupation not in index._objects(qid, 106)):
                qid = ""
            edits[key] = qid
    changes = []
    for (i, j), new in sorted(edits.items()):
        changes.append((i, j, items[i][j], new))
        items[i][j] = new
        types[i][j] = list(index.types(new)) if new else []
        if links[i][j]:
            statuses[i][j] = "reviewed_link" if new else "unresolved"
        else:
            statuses[i][j] = "reviewed_unlinked" if new else "unlinked"
    return changes


def apply_direct_identities(table, index, entities, types, statuses):
    """Check direct matches before type selection using body-only annotation matrices."""
    return _apply(table, index, entities, types, statuses, transfers=False)


def apply_identity_guards(table, index):
    """Apply annotations in place after transfer, returning (body row, column, old, new) edits."""
    h = len(table["header"])
    return _apply(table, index, table["entity"][h:], table["types"][h:], table["link_status"][h:],
                  transfers=True)
