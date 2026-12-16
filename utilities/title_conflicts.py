"""Reproduce the English November 2026 abstention list using source links only."""

from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import unicodedata
from zipfile import ZipFile

from utilities.wikimedia_snapshots import title_key


_DATA = Path(__file__).resolve().parents[1] / "corrections"
DEFAULT_TITLE_CONFLICTS = _DATA / "enwiki_20261101_title_conflicts.txt"
ADDITIONAL_TITLE_CONFLICTS = _DATA / "enwiki_20261101_additional_conflicts.txt"
OBSERVED_SHA256 = "1abe50d03f55c6de5208e578a4e756e0d59b3c220e64c62b767e1878da026c52"
ADDITIONAL_SHA256 = "32f4a9fa40b1de69c3e2d1ea88ef77d40cf9b40e76414256a890d6eb2fd95b32"
AUDITED_SHA256 = "ee728b0f590b2f58e05392821555c79d489943e8453cd824ade1068ccb5915c6"
_COUNTS_SHA256 = "d482d4a1ecebc180c3d54c257f4329fb4500e95969902c5f4b6b4384ae854de1"


def _plain_title(title):
    """Keep title keys, excluding markup, namespaces, control characters and item IDs."""
    return (bool(title) and not re.fullmatch(r"[Qq][0-9]+", title)
            and not any(c in ":#{}[]<>|" or unicodedata.category(c).startswith("C") for c in title))


def _read(path, expected):
    raw = Path(path).read_bytes()
    titles = raw.decode("utf-8").splitlines()
    if (not titles or titles != sorted(set(titles))
            or any(not _plain_title(t) or title_key(t) != t for t in titles)
            or raw != ("\n".join(titles) + "\n").encode("utf-8")):
        raise ValueError(f"{path}: expected sorted, unique, normalized UTF-8 titles with LF endings")
    if sha256(raw).hexdigest() != expected:
        raise ValueError(f"{path}: title conflict SHA-256 mismatch")
    return frozenset(titles)


def _complete(catalog):
    if not catalog.complete:
        raise ValueError("Title conflicts need a complete Wikipedia catalog")


def load_title_conflicts(path=DEFAULT_TITLE_CONFLICTS, *, catalog=None, include_additional=False):
    """Return archived abstentions, optionally extended to all rebuilt NILs with enwiki sitelinks."""
    titles = _read(path, OBSERVED_SHA256)
    if include_additional:
        titles |= _read(ADDITIONAL_TITLE_CONFLICTS, ADDITIONAL_SHA256)
    if catalog is not None:
        _complete(catalog)
        for title in titles:
            if catalog.resolve(title) != (title, False):
                raise ValueError(f"Disputed title is no longer absent from the catalog: {title!r}")
    return titles


def observed_title_counts(tables, catalog):
    """Count absent targets of unresolved body links. Never transfer an assigned label."""
    _complete(catalog)
    links = Counter()
    for table in tables:
        if table["source"]["wiki"] != "enwiki":
            raise ValueError("Expected enwiki source tables")
        offset = len(table["header"])
        rows = zip(table["link_status"], table["link"], table["entity"], strict=True)
        for row, (statuses, targets, items) in enumerate(rows):
            if row < offset or "unresolved" not in statuses:
                continue
            for status, link, item in zip(statuses, targets, items, strict=True):
                if status != "unresolved":
                    continue
                if item:
                    raise ValueError("An unresolved cell cannot have an assigned item")
                if link:
                    links[link] += 1
    counts = Counter()
    for link, count in links.items():
        title = title_key(link, link=True)
        if _plain_title(title) and catalog.resolve(title) == (title, False):
            counts[title] += count
    return counts


def verify_observed_conflicts(archive, catalog):
    """Independently reconstruct the 749 keys and their frequencies from the audited input."""
    _complete(catalog)
    with Path(archive).open("rb") as stream:
        digest = sha256()
        for block in iter(lambda: stream.read(1 << 20), b""):
            digest.update(block)
        if digest.hexdigest() != AUDITED_SHA256:
            raise ValueError("Expected the pinned audited ZIP (SHA-256 mismatch)")
        with ZipFile(stream) as source:
            payloads = (source.read(member) for member in source.infolist()
                        if member.filename.startswith("json/") and member.filename.endswith(".json"))
            tables = (json.loads(raw) for raw in payloads if b'"unresolved"' in raw)
            counts = observed_title_counts(tables, catalog)
    evidence = "".join(f"{key}\t{counts[key]}\n" for key in sorted(counts))
    if (counts.keys() != load_title_conflicts(catalog=catalog)
            or sha256(evidence.encode("utf-8")).hexdigest() != _COUNTS_SHA256):
        raise ValueError("Observed title set or witness frequencies differ from pinned evidence")
    return counts
