"""Open compressed Wikimedia dumps and resolve Wikipedia titles and redirects."""

import bz2
from dataclasses import dataclass
import gzip
from hashlib import sha256
from html import unescape
from html.entities import html5
import logging
from pathlib import Path
import re
import sqlite3
from time import monotonic
import unicodedata
from urllib.parse import unquote
import xml.etree.ElementTree as ET


LOGGER = logging.getLogger(__name__)
LINK_CHARACTER_REFERENCE = re.compile(r"&(?:#[0-9]{1,10}|#[xX][0-9A-Fa-f]{1,8}|[A-Za-z][A-Za-z0-9]*);")
COUNTRY_DATA_PREFIX = "Template:Country data "
COUNTRY_DATA_ALIAS = re.compile(r"^\s*\|\s*alias\s*=[ \t]*([^{}\[\]<>|\r\n]+)$", re.MULTILINE)
COUNTRY_DATA_SHORTNAME = re.compile(r"^\s*\|\s*shortname alias\s*=[ \t]*([^{}\[\]<>|\r\n]+)$", re.MULTILINE)
REDIRECT_WIKILINK = re.compile(r"^\s*#redirect\s*:?\s*\[\[([^\[\]|\r\n]+)", re.IGNORECASE)


def open_snapshot(path, mode):
    """Open an uncompressed, gzip or bzip2 snapshot."""
    path = Path(path)
    options = {"encoding": "utf-8"} if "t" in mode else {}
    if path.suffix == ".bz2":
        return bz2.open(path, mode, **options)
    if path.suffix == ".gz":
        return gzip.open(path, mode, **options)
    return path.open(mode, **options)


def _decode_link_reference(match):
    reference = match[0]
    if reference.startswith("&#"):
        return unescape(reference)
    return html5.get(reference[1:], reference)


def split_link(link):
    """Return the normalized page title and a case-sensitive section key."""
    decoded = unquote(link)
    if "&" in decoded:
        decoded = LINK_CHARACTER_REFERENCE.sub(_decode_link_reference, decoded)
    title, _, anchor = decoded.partition("#")
    anchor = unicodedata.normalize("NFC", " ".join(anchor.replace("_", " ").split()))
    return title_key(title.strip().lstrip(":")), anchor


def title_key(title, *, link=False):
    """Build the same lookup key from a dump title or a raw wiki link."""
    if link:
        return split_link(title)[0]
    title = unicodedata.normalize("NFC", " ".join(title.replace("_", " ").split()))
    return title[:1].upper() + title[1:]


def read_title_conflicts(path):
    """Load a UTF-8 list of titles disputed by independent snapshot evidence."""
    path = Path(path)
    data = path.read_bytes()
    titles = frozenset(filter(None, (title_key(line) for line in data.decode("utf-8-sig").splitlines())))
    return titles, {"file": path.name, "sha256": sha256(data).hexdigest()}


@dataclass(frozen=True)
class WikipediaPage:
    id: str
    title: str
    text: str
    redirect: str | None
    namespace: str


class CountryData:
    """Resolve English Wikipedia flag aliases from the supplied template pages."""

    def __init__(self):
        self._templates = {}

    def add(self, page):
        if page.namespace != "10" or not page.title.startswith(COUNTRY_DATA_PREFIX):
            return
        title = title_key(page.title)
        redirect = title_key(page.redirect, link=True) if page.redirect else None
        aliases = COUNTRY_DATA_ALIAS.findall(page.text) if not redirect else []
        target = aliases[0].strip() if len(aliases) == 1 else None
        shortnames = COUNTRY_DATA_SHORTNAME.findall(page.text) if target else []
        shortname = shortnames[0].strip() if len(shortnames) == 1 else None
        record = (page.id, redirect, target, shortname)
        self._templates[title] = record if self._templates.get(title, record) == record else None

    def lookup(self, name):
        title = title_key(COUNTRY_DATA_PREFIX + name)
        seen = set()
        while title not in seen and (record := self._templates.get(title)):
            _, redirect, target, shortname = record
            if redirect is None:
                return (target, shortname or target) if target else None
            seen.add(title)
            title = redirect
        return None


def wikipedia_pages(path, *, expected_wiki=None):
    """Stream pages and compare the dump's database name with the requested edition."""
    with open_snapshot(path, "rb") as source:
        nodes = ET.iterparse(source, events=("start", "end"))
        _, root = next(nodes)
        if root.tag.rsplit("}", 1)[-1] != "mediawiki":
            raise ValueError(f"{path}: expected a Wikimedia XML dump")
        for event, node in nodes:
            if event != "end":
                continue
            tag = node.tag.rsplit("}", 1)[-1]
            if tag == "siteinfo":
                site = node.findtext("{*}dbname", "").strip()
                if expected_wiki and site and site != expected_wiki:
                    raise ValueError(f"{path}: dump belongs to {site}, expected {expected_wiki}")
                root.remove(node)
            if tag != "page":
                continue
            redirect = node.find("{*}redirect")
            page_id = node.findtext("{*}id", "")
            if not page_id.isascii() or not page_id.isdecimal():
                raise ValueError(f"{path}: Wikipedia page without a valid ID")
            yield WikipediaPage(
                page_id,
                node.findtext("{*}title", ""),
                node.findtext("{*}revision/{*}text", ""),
                redirect.get("title") if redirect is not None else None,
                node.findtext("{*}ns", "0"),
            )
            # Release processed pages so memory stays bounded as the dump grows.
            root.remove(node)


class WikipediaCatalog:
    """Track local page existence and redirects for a single Wikipedia edition."""

    def __init__(self, path, dumps, complete, *, wiki):
        self.complete = complete
        self.country_data = CountryData() if wiki == "enwiki" else None
        self._connection = sqlite3.connect(path)
        try:
            self._connection.execute(
                "CREATE TABLE pages (title TEXT PRIMARY KEY, redirect TEXT, id TEXT NOT NULL, "
                "fragment TEXT, ambiguous INTEGER NOT NULL DEFAULT 0) WITHOUT ROWID"
            )
            with self._connection:
                for position, dump in enumerate(dumps, 1):
                    LOGGER.info("Cataloging Wikipedia shard %d/%d: %s", position, len(dumps), dump)
                    pages = wikipedia_pages(dump, expected_wiki=wiki)
                    self._connection.executemany(
                        "INSERT INTO pages (title, redirect, id, fragment) VALUES (?, ?, ?, ?) "
                        "ON CONFLICT(title) DO UPDATE SET ambiguous=1 "
                        "WHERE pages.id <> excluded.id OR pages.redirect IS NOT excluded.redirect "
                        "OR pages.fragment IS NOT excluded.fragment",
                        self._catalog_rows(pages, dump),
                    )
                self._connection.execute(
                    "CREATE INDEX redirect_fragments ON pages(redirect, fragment) "
                    "WHERE fragment IS NOT NULL AND ambiguous=0"
                )
            self._sections_available = True
        except Exception:
            self._connection.close()
            raise

    def _catalog_rows(self, pages, dump):
        next_report = monotonic() + 60
        for count, page in enumerate(pages, 1):
            if count % 1000 == 0:
                now = monotonic()
                if now >= next_report:
                    LOGGER.info("Cataloged %s pages from %s", f"{count:,}", dump)
                    next_report = now + 60
            if page.title:
                if self.country_data is not None:
                    self.country_data.add(page)
                title = title_key(page.title)
                redirect, anchor = split_link(page.redirect) if page.redirect else (None, "")
                if redirect and page.namespace == "0" and not anchor:
                    raw = REDIRECT_WIKILINK.match(page.text)
                    if raw:
                        raw_title, raw_anchor = split_link(raw[1])
                        if raw_title == redirect:
                            anchor = raw_anchor
                yield title, redirect, page.id, anchor if page.namespace == "0" and anchor else None

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self._connection.close()

    def _find_title(self, title):
        return self._connection.execute("SELECT redirect, ambiguous FROM pages WHERE title=?", (title,)).fetchone()

    def section_redirects(self, title, anchor):
        if not getattr(self, "_sections_available", False):
            return ()
        return tuple(source for source, in self._connection.execute(
            "SELECT title FROM pages WHERE redirect=? AND fragment=? AND ambiguous=0", (title, anchor),
        ))

    def redirect_fragment(self, source):
        """Return the exact destination and fragment of an unambiguous redirect."""
        if not getattr(self, "_sections_available", False):
            return None
        return self._connection.execute(
            "SELECT redirect, fragment FROM pages WHERE title=? AND fragment IS NOT NULL AND ambiguous=0", (source,),
        ).fetchone()

    def resolve(self, title):
        """Return the normalized destination and whether its page is in the dump.

        A missing destination in a partial dump can still have a Wikidata sitelink.
        For an ambiguous title, a redirect cycle, or a broken redirect in a
        complete dump, the title is None.
        """
        key = title
        visited = set()
        while key not in visited:
            row = self._find_title(key)
            if row is None:
                if visited and self.complete:
                    return None, False
                return key, False
            redirect, ambiguous = row
            if ambiguous:
                return None, False
            if redirect is None:
                return key, True
            visited.add(key)
            key = redirect
        return None, False
