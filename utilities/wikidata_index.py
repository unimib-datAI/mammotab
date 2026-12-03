"""Build and query the local SQLite index of Wikidata sitelinks, names, and claims."""

from contextlib import closing
import json
import logging
import os
from pathlib import Path
import re
import sqlite3
import tempfile
from time import monotonic
import unicodedata

from utilities.wikimedia_snapshots import open_snapshot, title_key


SCHEMA_VERSION = 2
INTENTIONAL_REDIRECT_BADGE = "Q70894304"
FILM_TITLE_QUALIFIER = re.compile(r"\([^)]*\bfilm\)", re.IGNORECASE)
LOGGER = logging.getLogger(__name__)
SCHEMA = """
CREATE TABLE metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE items (id INTEGER PRIMARY KEY);
CREATE TABLE titles (
    wiki TEXT NOT NULL, title TEXT NOT NULL, item INTEGER NOT NULL,
    PRIMARY KEY (wiki, title, item)
) WITHOUT ROWID;
CREATE TABLE intentional_redirects (
    wiki TEXT NOT NULL, title TEXT NOT NULL, item INTEGER NOT NULL,
    PRIMARY KEY (wiki, title, item)
) WITHOUT ROWID;
CREATE TABLE names (
    item INTEGER NOT NULL, lang TEXT NOT NULL, search TEXT NOT NULL,
    value TEXT NOT NULL, alias INTEGER NOT NULL,
    PRIMARY KEY (item, lang, alias, value)
) WITHOUT ROWID;
CREATE TABLE descriptions (
    item INTEGER NOT NULL, lang TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (item, lang)
) WITHOUT ROWID;
CREATE TABLE claims (
    subject INTEGER NOT NULL, object INTEGER NOT NULL, property INTEGER NOT NULL,
    PRIMARY KEY (subject, object, property)
) WITHOUT ROWID;
CREATE TABLE common_types (item INTEGER PRIMARY KEY);
"""


def entity_number(value, prefix="Q"):
    if isinstance(value, str) and value.startswith(prefix):
        digits = value[1:]
        if digits.isascii() and digits.isdecimal() and len(digits) < 19:
            return int(digits)
    return None


def name_key(label):
    return unicodedata.normalize("NFC", " ".join(label.split())).casefold()


def language_for_wiki(wiki):
    return wiki.removesuffix("wiki").replace("_", "-")


def _read_entities(path):
    # Wikimedia writes one entity per line, so the complete array can be streamed.
    with open_snapshot(path, "rt") as source:
        in_array = False
        trailing_comma = None
        closed = False
        for line_number, line in enumerate(source, 1):
            line = line.strip()
            if not line:
                continue
            if line == "[" and not in_array and trailing_comma is None:
                in_array = True
                continue
            if line == "]" and in_array and not closed and not trailing_comma:
                closed = True
                continue
            if closed or (in_array and trailing_comma is False):
                raise ValueError(f"{path}:{line_number}: unexpected data in Wikidata snapshot")
            trailing_comma = in_array and line.endswith(",")
            try:
                entity = json.loads(line[:-1] if trailing_comma else line)
            except json.JSONDecodeError as error:
                raise ValueError(f"{path}:{line_number}: {error.msg}") from error
            if not isinstance(entity, dict):
                raise ValueError(f"{path}:{line_number}: expected an entity object")
            yield entity
        if in_array and not closed:
            raise ValueError(f"{path}: incomplete Wikidata snapshot")


def _entity_claims(item, claims):
    """Yield item-valued claims at the highest non-deprecated rank for each property."""
    for property_id, statements in claims.items():
        property_number = entity_number(property_id, "P")
        if property_number is None:
            continue
        preferred = any(statement.get("rank") == "preferred" for statement in statements)
        for statement in statements:
            rank = statement.get("rank")
            if rank == "deprecated" or (preferred and rank != "preferred"):
                continue
            snak = statement.get("mainsnak", {})
            if snak.get("snaktype") != "value":
                continue
            value = snak.get("datavalue", {}).get("value")
            target = entity_number(value.get("id")) if isinstance(value, dict) else None
            if target is not None:
                yield item, target, property_number


def _store_batch(connection, rows):
    items, titles, redirects, names, claims, descriptions = rows
    with connection:
        connection.executemany("INSERT INTO items VALUES (?)", items)
        connection.executemany("INSERT OR IGNORE INTO titles VALUES (?, ?, ?)", titles)
        connection.executemany("INSERT OR IGNORE INTO intentional_redirects VALUES (?, ?, ?)", redirects)
        connection.executemany("INSERT OR IGNORE INTO names VALUES (?, ?, ?, ?, ?)", names)
        connection.executemany("INSERT OR IGNORE INTO claims VALUES (?, ?, ?)", claims)
        connection.executemany("INSERT INTO descriptions VALUES (?, ?, ?)", descriptions)
    for batch in rows:
        batch.clear()


def build_index(snapshot, output, wikis):
    """Build the SQLite index beside its destination and publish it when complete."""
    output = Path(output)
    if output.exists():
        raise FileExistsError(f"Index already exists: {output}")
    if not wikis or any(not wiki.endswith("wiki") or len(wiki) <= 4 for wiki in wikis):
        raise ValueError("Select Wikipedia site IDs such as enwiki or itwiki")
    wikis = sorted(set(wikis))
    languages = {language_for_wiki(wiki) for wiki in wikis}
    rows = ([], [], [], [], [], [])
    items, titles, redirects, names, claims, descriptions = rows
    count = 0
    descriptor, filename = tempfile.mkstemp(prefix=".wikidata-", suffix=".sqlite", dir=output.parent)
    os.close(descriptor)
    temporary = Path(filename)
    try:
        LOGGER.info("Reading Wikidata snapshot %s", Path(snapshot).name)
        next_report = monotonic() + 60
        with closing(sqlite3.connect(temporary)) as connection:
            connection.executescript(SCHEMA)
            for entity in _read_entities(snapshot):
                number = entity_number(entity.get("id"))
                if number is None or entity.get("type") != "item":
                    continue
                count += 1
                items.append((number,))
                sitelinks = entity.get("sitelinks", {})
                for wiki in wikis:
                    sitelink = sitelinks.get(wiki, {})
                    link = sitelink.get("title")
                    if link:
                        record = (wiki, title_key(link), number)
                        titles.append(record)
                        if INTENTIONAL_REDIRECT_BADGE in (sitelink.get("badges") or ()):
                            redirects.append(record)
                for lang in languages:
                    label = entity.get("labels", {}).get(lang, {}).get("value")
                    if label:
                        names.append((number, lang, name_key(label), label, 0))
                    description = entity.get("descriptions", {}).get(lang, {}).get("value")
                    if description:
                        descriptions.append((number, lang, description))
                    for alias in entity.get("aliases", {}).get(lang, []):
                        value = alias.get("value")
                        if value:
                            names.append((number, lang, name_key(value), value, 1))
                claims.extend(_entity_claims(number, entity.get("claims", {})))
                if len(items) >= 5000 or len(claims) >= 100000:
                    _store_batch(connection, rows)
                    now = monotonic()
                    if now >= next_report:
                        LOGGER.info("Stored %s Wikidata items", f"{count:,}")
                        next_report = now + 60
            if not count:
                raise ValueError(f"No Wikidata items in {snapshot}")
            _store_batch(connection, rows)
            LOGGER.info("Read %s Wikidata items. Building SQLite search indexes", f"{count:,}")
            with connection:
                connection.execute("CREATE INDEX names_search ON names (lang, search, item)")
                connection.execute("CREATE INDEX instances ON claims (object) WHERE property = 31")
                connection.execute(
                    "INSERT INTO common_types SELECT object FROM claims WHERE property = 31 "
                    "GROUP BY object ORDER BY count(*) DESC, object LIMIT 5000"
                )
                connection.executemany(
                    "INSERT INTO metadata VALUES (?, ?)",
                    {"snapshot": Path(snapshot).name, "wikis": json.dumps(wikis), "items": str(count)}.items(),
                )
                connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
        os.link(temporary, output)
    finally:
        temporary.unlink()
    return count


class WikidataIndex:
    """Read-only facts for title lookup, annotation and dataset export."""

    def __init__(self, path):
        path = Path(path).resolve()
        self._connection = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
        try:
            version, = self._connection.execute("PRAGMA user_version").fetchone()
            if version not in {1, SCHEMA_VERSION}:
                raise ValueError(f"Unsupported Wikidata index version {version} in {path}")
            self.version = version
            self.metadata = dict(self._connection.execute("SELECT key, value FROM metadata"))
            self.wikis = tuple(json.loads(self.metadata["wikis"]))
        except Exception:
            self._connection.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self._connection.close()

    def _values(self, query, parameters, prefix=""):
        return tuple(prefix + str(value) for value, in self._connection.execute(query, parameters))

    def title(self, wiki, link, *, normalized=False):
        return self._values(
            "SELECT item FROM titles WHERE wiki=? AND title=? ORDER BY item",
            (wiki, link if normalized else title_key(link, link=True)), "Q",
        )

    def intentional_redirect(self, wiki, normalized_title):
        if self.version == 1:
            return ()
        return self._values(
            "SELECT item FROM intentional_redirects WHERE wiki=? AND title=? ORDER BY item",
            (wiki, normalized_title), "Q",
        )

    def has_item(self, item):
        return self._connection.execute(
            "SELECT 1 FROM items WHERE id=?", (entity_number(item),),
        ).fetchone() is not None

    def types(self, item):
        return self._objects(item, 31)

    def parents(self, item):
        return self._objects(item, 279)

    def countries_of_origin(self, item):
        return self._objects(item, 495)

    def sports(self, item):
        return self._objects(item, 641)

    def home_venues(self, item):
        return self._objects(item, 115)

    def administrative_territories(self, item):
        return self._objects(item, 131)

    def industries(self, item):
        return self._objects(item, 452)

    def occupations(self, item):
        return self._objects(item, 106)

    def film_languages(self, item):
        return self._objects(item, 364)

    def film_composers(self, item):
        return self._objects(item, 86)

    def part_of_series(self, item):
        return self._objects(item, 179)

    def film_title_candidates(self, wiki, label):
        """Return exact names and sitelinks, including film title disambiguators."""
        title = title_key(label)
        if not title:
            return ()
        candidates = set(self.label_candidates(language_for_wiki(wiki), label))
        candidates.update(self.title(wiki, title, normalized=True))
        matches = self._connection.execute(
            "SELECT title, item FROM titles WHERE wiki=? AND title>=? AND title<?",
            (wiki, f"{title} (", f"{title} )"),
        )
        candidates.update(f"Q{item}" for match, item in matches
                          if FILM_TITLE_QUALIFIER.fullmatch(match[len(title) + 1:]))
        return tuple(sorted(candidates, key=entity_number))

    def _objects(self, item, property_number):
        return self._values(
            "SELECT object FROM claims WHERE subject=? AND property=? ORDER BY object",
            (entity_number(item), property_number), "Q",
        )

    def common_types(self):
        return set(self._values("SELECT item FROM common_types", (), "Q"))

    def aliases(self, item, language):
        return self._values(
            "SELECT value FROM names WHERE item=? AND lang=? AND alias=1 ORDER BY value",
            (entity_number(item), language),
        )

    def names(self, item, language):
        return self._values(
            "SELECT value FROM names WHERE item=? AND lang=? ORDER BY alias, value",
            (entity_number(item), language),
        )

    def label_candidates(self, language, label):
        return self._values(
            "SELECT DISTINCT item FROM names WHERE lang=? AND search=? ORDER BY item",
            (language, name_key(label)), "Q",
        )

    def describe(self, item, language):
        parameters = (entity_number(item), language)
        label = self._connection.execute(
            "SELECT value FROM names WHERE item=? AND lang=? AND alias=0", parameters,
        ).fetchone()
        description = self._connection.execute(
            "SELECT value FROM descriptions WHERE item=? AND lang=?", parameters,
        ).fetchone()
        return (label[0] if label else "", description[0] if description else "")

    def predicates(self, subject, object_item):
        return self._values(
            "SELECT property FROM claims WHERE subject=? AND object=? ORDER BY property",
            (entity_number(subject), entity_number(object_item)), "P",
        )
