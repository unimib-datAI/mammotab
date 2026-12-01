"""Open compressed Wikimedia dumps and resolve Wikipedia titles and redirects."""

import bz2
from dataclasses import dataclass
import gzip
from pathlib import Path
import sqlite3
import unicodedata
from urllib.parse import unquote
import xml.etree.ElementTree as ET


def open_snapshot(path, mode):
    """Open an uncompressed, gzip or bzip2 snapshot."""
    path = Path(path)
    options = {"encoding": "utf-8"} if "t" in mode else {}
    if path.suffix == ".bz2":
        return bz2.open(path, mode, **options)
    if path.suffix == ".gz":
        return gzip.open(path, mode, **options)
    return path.open(mode, **options)


def title_key(title, *, link=False):
    """Build the same lookup key from a dump title or a raw wiki link."""
    if link:
        title = unquote(title).split("#", 1)[0].strip().lstrip(":")
    title = unicodedata.normalize("NFC", " ".join(title.replace("_", " ").split()))
    return title[:1].upper() + title[1:]


@dataclass(frozen=True)
class WikipediaPage:
    id: str
    title: str
    text: str
    redirect: str | None
    namespace: str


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
        self._connection = sqlite3.connect(path)
        try:
            self._connection.execute(
                "CREATE TABLE pages (title TEXT PRIMARY KEY, redirect TEXT) WITHOUT ROWID"
            )
            with self._connection:
                for dump in dumps:
                    pages = wikipedia_pages(dump, expected_wiki=wiki)
                    self._connection.executemany(
                        "INSERT OR IGNORE INTO pages VALUES (?, ?)",
                        ((title_key(page.title), title_key(page.redirect, link=True) if page.redirect else None)
                         for page in pages if page.title),
                    )
        except Exception:
            self._connection.close()
            raise

    def __enter__(self):
        return self

    def __exit__(self, *exc_info):
        self._connection.close()

    def resolve(self, title):
        """Return the normalized destination and whether its page is in the dump.

        A missing destination in a partial dump can still have a Wikidata sitelink.
        For a redirect cycle or a broken redirect in a complete dump, the title is None.
        """
        key = title
        visited = set()
        while key not in visited:
            row = self._connection.execute("SELECT redirect FROM pages WHERE title=?", (key,)).fetchone()
            if row is None:
                if visited and self.complete:
                    return None, False
                return key, False
            redirect, = row
            if redirect is None:
                return key, True
            visited.add(key)
            key = redirect
        return None, False
