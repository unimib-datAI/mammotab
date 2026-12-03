"""Recover repeated film names within a column with a verified series scope."""

from collections import defaultdict

from utilities.tables import body
from utilities.wikidata_index import name_key


FILM_STATUS = "row_p179"


def infer_film_mentions(table, entity_rows, status_rows, *, exact_title_candidates, series, is_film, direct_evidence):
    """Yield body-cell film annotations corroborated by their explicit source links."""
    headers = table.get("header")
    if not headers:
        return
    columns = [column for column, heading in enumerate(headers[-1]) if name_key(heading) == "film"]
    if not columns:
        return
    source = body(table, "link")
    text = body(table, "text")
    for column in columns:
        rows = [(label[column], link[column], items[column], statuses[column])
                for label, link, items, statuses in zip(text, source, entity_rows, status_rows)]
        anchors = defaultdict(set)
        films = set()
        for label, link, item, status in rows:
            if not link:
                continue
            if item and status in direct_evidence and is_film(item):
                anchors[name_key(label)].add(item)
                films.add(item)
            else:
                anchors[name_key(label)].add("")
        if len(films) < 3:
            continue
        signatures = {frozenset(series(film)) for film in films}
        if len(signatures) != 1 or not next(iter(signatures)):
            continue

        for row, (label, link, item, status) in enumerate(rows):
            if not label or link or item or status != "unlinked":
                continue
            observed = anchors.get(name_key(label), ())
            if len(observed) != 1 or "" in observed:
                continue
            matches = {candidate for candidate in exact_title_candidates(label) if is_film(candidate)}
            if matches == observed:
                yield row, column, next(iter(observed)), FILM_STATUS
