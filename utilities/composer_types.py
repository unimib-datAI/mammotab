"""Refine film composer columns using row-level Wikidata credits."""

from collections import defaultdict
from functools import lru_cache
import re

from utilities.actor_types import HUMAN_TYPE
from utilities.language_types import FILM_HEADINGS, FILM_TYPE, MAX_PARENT_HOPS
from utilities.tables import body
from utilities.wikidata_index import entity_number, name_key


COMPOSER_TYPE = "Q36834"
MUSIC_VIDEO = "Q193977"
COMPOSER_HEADINGS = {"composer", "composers", "composer(s)", "music composer", "score composer"}
SCORE_HEADINGS = ("film", "year", "score composer")
FILM_YEAR = re.compile(r"[1-9][0-9]{3}")
SOUNDTRACK_SUFFIX = " (soundtrack)"


def refine_composer_type(headings, column, current_type, text, entities, statuses, *, label_candidates,
                         types, ancestors, film_composers, occupations, direct_evidence, row_threshold):
    """Return composer and its coverage when film credits confirm the visible names."""
    if current_type not in ("", HUMAN_TYPE) or headings[column].strip().casefold() not in COMPOSER_HEADINGS or not text:
        return None
    film_columns = [index for index, name in enumerate(headings) if name.strip().casefold() in FILM_HEADINGS]
    if len(film_columns) != 1:
        return None
    film_column, = film_columns
    films = (items[film_column] if methods[film_column] in direct_evidence else ""
             for items, methods in zip(entities, statuses))
    values = [row[column] for row in text]
    credits = (items[column] for items in entities)
    return _composer_type(values, credits, films, label_candidates=label_candidates, types=types, ancestors=ancestors,
                          film_composers=film_composers, occupations=occupations, row_threshold=row_threshold)


def refine_sibling_composer_types(tables, *, label_candidates, types, ancestors, film_composers, occupations,
                                  direct_evidence, row_threshold):
    """Return CTA refinements anchored by film titles and years in the same Wikipedia page."""
    candidates = [(name, table, columns) for name, table in tables if (columns := _score_columns(table)) is not None]
    if len(candidates) < 2:
        return []

    donors = defaultdict(set)
    for _, table, (film, year, _) in candidates:
        for row, links, items, methods in zip(*(body(table, field) for field in ("text", "link", "entity", "link_status"))):
            key = _film_key(row[film], row[year])
            if key and links[film] and entity_number(items[film]) is not None and methods[film] in direct_evidence:
                donors[key].add(items[film])

    refined = []
    for name, table, (film, year, composer) in candidates:
        if table["col_type_perfect"][composer] not in ("", HUMAN_TYPE):
            continue
        text, links, entities, statuses = (body(table, field) for field in ("text", "link", "entity", "link_status"))
        if not text or any(link[film] or entity[film] or status[film] != "unlinked"
                           for link, entity, status in zip(links, entities, statuses)):
            continue
        film_votes = _sibling_film_votes(text, film, year, donors)
        if film_votes is None:
            continue
        values = [row[composer] for row in text]
        credits = (items[composer] for items in entities)
        result = _composer_type(values, credits, film_votes, label_candidates=label_candidates, types=types,
                                ancestors=ancestors, film_composers=film_composers, occupations=occupations,
                                row_threshold=row_threshold(len(text)))
        if result:
            refined.append((name, composer, result))
    return refined


def _score_columns(table):
    if table["header"]:
        headings = [title.strip().casefold() for title in table["header"][-1]]
        if all(headings.count(role) == 1 for role in SCORE_HEADINGS):
            return tuple(headings.index(role) for role in SCORE_HEADINGS)
    return None


def _film_key(title, year):
    name = name_key(title)
    year = year.strip()
    return (name, year) if name and FILM_YEAR.fullmatch(year) else None


def _sibling_film_votes(text, film, year, donors):
    films = []
    for row in text:
        title = name_key(row[film])
        key = _film_key(title.removesuffix(SOUNDTRACK_SUFFIX), row[year]) if title.endswith(SOUNDTRACK_SUFFIX) else None
        choices = donors.get(key, ())
        if len(choices) > 1:
            return None
        films.append(next(iter(choices)) if choices else "")
    return films


def _composer_type(values, credits, film_votes, *, label_candidates, types, ancestors, film_composers, occupations,
                   row_threshold):
    def has_class(kinds, expected):
        return any(kind == expected or expected in ancestors(kind, MAX_PARENT_HOPS) for kind in kinds)

    @lru_cache(maxsize=256)
    def is_composer(item):
        return has_class(types(item), HUMAN_TYPE) and has_class(occupations(item), COMPOSER_TYPE)

    @lru_cache(maxsize=256)
    def is_film(item):
        kinds = types(item)
        return has_class(kinds, FILM_TYPE) and not has_class(kinds, MUSIC_VIDEO)

    agreed = 0
    films, composers = set(), set()
    for value, credit, film in zip(values, credits, film_votes):
        if entity_number(credit) is not None and not is_composer(credit):
            return None
        value = value.strip()
        if not value or not film or not is_film(film):
            continue
        candidates = set(film_composers(film)).intersection(label_candidates(value))
        matches = {candidate for candidate in candidates if is_composer(candidate)}
        if len(matches) != 1:
            continue
        composer, = matches
        if credit and credit != composer:
            continue
        agreed += 1
        films.add(film)
        composers.add(composer)

    coverage = agreed / len(values)
    if len(films) >= 3 and len(composers) >= 3 and coverage >= row_threshold:
        return COMPOSER_TYPE, coverage
    return None
