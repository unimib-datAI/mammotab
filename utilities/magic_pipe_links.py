"""Recover a literal English Wikipedia link alias from a validated checkpoint cell."""

from dataclasses import dataclass
import re
import unicodedata

from utilities.utils import clean_cell
from utilities.wikidata_index import name_key
from utilities.wikimedia_snapshots import title_key


_PIPE = "{{!}}"
_NON_LITERAL = re.compile(r"[\x00-\x1f\x7f{}\[\]<>|%:#&]|''")
_GAME_LIST = re.compile(r"list of (?:.+ )?games")
_PLATFORM_GAME_LIST = re.compile(r"list of (.+) games", re.IGNORECASE)
_RACING_SERIES = re.compile(r"(?:[0-9]{4} )?gt[0-9]* (?:[\w-]+ )*(?:series|championship)")
_GAME_HEADINGS = {"name", "title", "game", "games", "game title", "video game", "video games"}
_GAME_PLATFORMS = {"platform", "platforms", "stated compatibility"}
_VIDEO_GAME = "Q7889"
_HUMAN = "Q5"
_RACING_DRIVER = "Q10349745"
_GAME_QUALIFIER = " (video game)"
_DRIVER_QUALIFIER = " (racing driver)"
# This exact joint branding is printed on the Electron releases of Exile and Ricochet.
_PUBLISHER_COLABELS = {"superior/acornsoft": frozenset({"superior software"})}


@dataclass(frozen=True)
class MagicPipeLink:
    title: str
    alias: str
    legacy_text: str


@dataclass(frozen=True)
class GameReleaseRow:
    platform_title: str
    compatibility: str
    publisher: str


def parse_magic_pipe_link(raw):
    """Split exactly one magic pipe surrounded by literal title and alias text."""
    authored = raw.replace("_", " ")
    target, separator, label = authored.partition(_PIPE)
    if not separator or not target.strip() or not label.strip() or _NON_LITERAL.search(target + label):
        return None
    alias = label.strip()
    if clean_cell(f"[[{target}|{label}]]") != alias:
        return None
    return MagicPipeLink(title_key(target), alias, clean_cell(f"[[{authored}]]"))


def recover_magic_pipe_link(raw, checkpoint_text, *, allow_restored=False):
    """Require the concatenated display or an already restored literal alias."""
    repair = parse_magic_pipe_link(raw)
    return repair if repair and (repair.legacy_text == checkpoint_text or allow_restored and repair.alias == checkpoint_text) else None


def magic_pipe_role(header, column, source_title):
    """Identify the two corroborated annotation roles from the source and table."""
    if not header or column < 0 or any(column >= len(row) for row in header):
        return None
    source = name_key(source_title)
    leaves = {name_key(value) for value in header[-1]}
    leaf = name_key(header[-1][column])
    if (_GAME_LIST.fullmatch(source) and leaf in _GAME_HEADINGS
            and {"publisher", "release date"} <= leaves and _GAME_PLATFORMS.intersection(leaves)):
        return "video_game"
    if not (leaf == "gt3" and _RACING_SERIES.fullmatch(source)):
        return None
    ancestor_roles = {name_key(row[column]) for row in header[:-1]}
    parent_row_roles = {name_key(value) for row in header[:-1] for value in row}
    if {"driver", "drivers"}.intersection(ancestor_roles) and {"team", "car", "engine", "rounds"} <= parent_row_roles:
        return "racing_driver"
    return None


def magic_pipe_release_row(header, column, source_title, text_row):
    """Read the scoped platform and publisher evidence from a game's row."""
    if magic_pipe_role(header, column, source_title) != "video_game":
        return None
    platform = _PLATFORM_GAME_LIST.fullmatch(" ".join(source_title.split()))
    leaves = tuple(map(name_key, header[-1]))
    publishers = [index for index, role in enumerate(leaves) if role == "publisher"]
    compatibility = [index for index, role in enumerate(leaves) if role in _GAME_PLATFORMS]
    if platform is None or len(publishers) != 1 or len(compatibility) != 1 or len(text_row) != len(leaves):
        return None
    publisher = text_row[publishers[0]].strip()
    platform_text = text_row[compatibility[0]].strip()
    if publisher and platform_text:
        return GameReleaseRow(platform.group(1), platform_text, publisher)
    return None


def magic_pipe_release_matches(repair, release, *, label, types, platform_names, publisher_names, on_platform):
    """Corroborate an exact-named game with its declared platform and publisher.

    The caller resolves the table platform to an item. The candidate must carry
    that platform directly, and publisher names come from its publisher claims.
    """
    if (release is None or not on_platform or _VIDEO_GAME not in types
            or name_key(label) != name_key(repair.alias)):
        return False
    compatibility_names = {name_key(value) for value in release.compatibility.split("/")}
    if not compatibility_names.intersection(map(name_key, platform_names)):
        return False
    publisher = name_key(release.publisher)
    expected_names = _PUBLISHER_COLABELS.get(publisher, {publisher})
    return bool(expected_names.intersection(map(name_key, publisher_names)))


def _same_driver_name(alias, value):
    visible, name = name_key(alias), name_key(value)
    if visible == name:
        return True
    if not visible.isascii():
        return False
    folded = "".join(char for char in unicodedata.normalize("NFD", name) if not unicodedata.combining(char))
    return visible == folded


def magic_pipe_matches(repair, role, *, method, types, names, occupations=()):
    """Corroborate a unique candidate for the alias without trusting broad redirects."""
    if method not in {"title", "redirect"}:
        return False
    alias = name_key(repair.alias)
    if role == "video_game" and _VIDEO_GAME in types:
        if names:
            return alias == name_key(names[0])
        return (method == "title" and repair.title.endswith(_GAME_QUALIFIER)
                and alias == name_key(repair.title.removesuffix(_GAME_QUALIFIER)))
    if role == "racing_driver" and _HUMAN in types and _RACING_DRIVER in occupations and names:
        return (repair.title.endswith(_DRIVER_QUALIFIER)
                and _same_driver_name(repair.alias, repair.title.removesuffix(_DRIVER_QUALIFIER))
                and _same_driver_name(repair.alias, names[0]))
    return False
