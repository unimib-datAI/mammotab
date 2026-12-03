"""Recover a language column type from film-language statements."""

from functools import lru_cache


LANGUAGE_TYPE = "Q34770"
FILM_TYPE = "Q11424"
NATURAL_LANGUAGE_TYPES = {"Q33742", "Q1288568", "Q20162172"}
LANGUAGE_HEADINGS = {"language", "language(s)"}
FILM_HEADINGS = {"film", "films", "film(s)", "movie", "movies", "title"}
EMPTY_VALUES = {"", "-", "—", "−", "n/a", "none"}
MAX_PARENT_HOPS = 3


def refine_language_type(headings, column, current_type, text, entities, statuses, *, label_candidates,
                         types, ancestors, film_languages, direct_evidence, row_threshold):
    """Return the language type and coverage supported by directly linked films."""
    if current_type or headings[column].strip().casefold() not in LANGUAGE_HEADINGS or not text:
        return None
    film_columns = [index for index, name in enumerate(headings) if name.strip().casefold() in FILM_HEADINGS]
    if len(film_columns) != 1:
        return None
    film_column, = film_columns

    def has_type(item, kind):
        return any(candidate == kind or kind in ancestors(candidate, MAX_PARENT_HOPS) for candidate in types(item))

    @lru_cache(maxsize=256)
    def natural_language(value):
        matches = {candidate for candidate in label_candidates(value)
                   if not NATURAL_LANGUAGE_TYPES.isdisjoint(types(candidate)) and has_type(candidate, LANGUAGE_TYPE)}
        return next(iter(matches)) if len(matches) == 1 else None

    populated = typed = agreed = 0
    films, languages = set(), set()
    for row, items, methods in zip(text, entities, statuses):
        value = row[column].strip()
        if value.casefold() in EMPTY_VALUES:
            continue
        populated += 1
        language = natural_language(value)
        if not language:
            continue
        typed += 1
        if items[column] and items[column] != language:
            continue
        film = items[film_column]
        if not film or methods[film_column] not in direct_evidence or not has_type(film, FILM_TYPE):
            continue
        if language not in film_languages(film):
            continue
        agreed += 1
        films.add(film)
        languages.add(language)

    coverage = agreed / len(text)
    if 10 * typed >= 9 * populated and len(films) >= 3 and len(languages) >= 2 and coverage >= row_threshold:
        return LANGUAGE_TYPE, coverage
    return None
