"""Resolve Wikidata entities, infer column types, and vote for column predicates."""

from collections import Counter
from functools import lru_cache
import re

from utilities.actor_family_sections import FAMILY_SECTION_ACTOR_STATUS, actor_family_section_item
from utilities.actor_types import refine_actor_type
from utilities.book_section_mentions import BOOK_SECTION_STATUS, book_section_item
from utilities.california_assembly_mentions import california_member_district_redirect
from utilities.column_role_types import navigation_type_evidence, refine_repeated_location_type
from utilities.composer_types import refine_composer_type, refine_sibling_composer_types
from utilities.country_topic_mentions import COUNTRY_TOPIC_STATUS, country_topic_item
from utilities.cpa_context import (
    contradicts_match_venue, contradicts_property, contradicts_winner, is_person_page,
    olympic_gold_medalist_pairs, repeated_timeline_heading,
)
from utilities.driver_types import refine_driver_type
from utilities.election_party_mentions import ELECTION_PARTY_STATUS, POLITICAL_PARTY, election_party_mentions
from utilities.film_mentions import FILM_STATUS, infer_film_mentions
from utilities.identity_guards import apply_direct_identities
from utilities.industry_mentions import INDUSTRY_STATUS, industry_mentions
from utilities.predicate_guards import filter_predicates
from utilities.jurisdiction_topic_mentions import ECONOMY_COUNTRY_STATUS, ELECTION_STATE_STATUS, jurisdiction_topic_item
from utilities.language_types import refine_language_type
from utilities.linked_cell_values import (
    ATHLETICS_RESULT_ROLES, COMPETITION_PHASE_HEADINGS, CYCLING_POSITION_HEADINGS, CYCLING_ROSTER_PREFIX, OLYMPIC_EDITION,
    SEASON_RESULT_ROLES, annual_sport_result_columns, is_linked_annual_sport_result, is_linked_athletics_result,
    is_linked_competition_phase, is_linked_cycling_result, is_linked_non_entity_value, is_linked_olympic_calendar_mark,
    is_linked_round_of_season, is_linked_tournament_result, olympic_calendar_columns, tournament_result_columns,
)
from utilities.link_repairs import BIDI_MARK, repair_wikilink, title_matches_repaired_text
from utilities.magic_pipe_links import (
    magic_pipe_matches, magic_pipe_release_matches, magic_pipe_release_row, magic_pipe_role, recover_magic_pipe_link,
)
from utilities.monastic_foundations import monastic_foundation_conflicts
from utilities.occupation_mentions import OCCUPATION_HEADINGS, occupation_mention
from utilities.perpetrator_mentions import PERPETRATOR_STATUS, perpetrator_mention
from utilities.rugby_positions import POSITION, RUGBY_LEAGUE, RUGBY_LEAGUE_POSITION, position_label
from utilities.section_link_evidence import by_election_district_redirect, by_election_self_navigation
from utilities.section_role_mentions import (
    BASKETBALL_GUARD_STATUS, BASKETBALL_POSITION_TYPE, MUNICIPAL_VENUE_STATUS, basketball_guard_headings,
    basketball_guard_item, municipal_venue_item, soundtrack_album_uses_film_link,
)
from utilities.tables import (
    body, classify_columns, is_identifier_column, link_counts, project_table, rebuild_cells, remove_campaign_navigation,
    remove_result_navigation, year_type_evidence,
)
from utilities.template_link_repairs import PARTY_COLOR, template_link_repair
from utilities.title_template_expansions import expand_title_template
from utilities.tokenizer import Tokenizer
from utilities.venue_mentions import CITY_STATUS, VENUE_STATUS, infer_venue_mentions
from utilities.venue_redirects import VENUE_ROLES, venue_redirect_conflicts
from utilities.venue_types import refined_venue_type
from utilities.wikidata_index import entity_number, language_for_wiki, name_key
from utilities.wikimedia_snapshots import split_link, title_key


DIRECT_ITEM = re.compile(r":?d:(Q[0-9]+)\Z", re.IGNORECASE)
VISIBLE_ITEM = re.compile(r"\bQ[0-9]+\b")
CTA_MAX_PARENT_HOPS = 3
CTA_MISSING_VALUES = {"", "-", "—", "−", "n/a", "none"}
LIST_ARTICLE = "Q13406463"
DISAMBIGUATION_PAGE = "Q4167410"
FILM = "Q11424"
FILM_SERIES = "Q24856"
MUSIC_VIDEO = "Q193977"
ORIGIN_STATUS = "row_p495"
OCCUPATION_TITLE_STATUS = "occupation_title"
TEMPLATE_POSITION_STATUS = "template_position"
EXPANDED_PIPE_STATUS = "expanded_pipe"
PIPE_GAME_RELEASE_STATUS = "row_p400_p123"
ROW_INFERRED_STATUSES = {ORIGIN_STATUS, VENUE_STATUS, CITY_STATUS, FILM_STATUS}
PROPERTY_DERIVED_STATUSES = ROW_INFERRED_STATUSES | {
    INDUSTRY_STATUS, PIPE_GAME_RELEASE_STATUS, PERPETRATOR_STATUS, ELECTION_PARTY_STATUS,
    ECONOMY_COUNTRY_STATUS, ELECTION_STATE_STATUS, MUNICIPAL_VENUE_STATUS,
}
JURISDICTION_TOPIC_STATUSES = {ECONOMY_COUNTRY_STATUS, ELECTION_STATE_STATUS}
# Proposed items must not change the independent CPA vote or its denominator.
CPA_EXCLUDED_STATUSES = PROPERTY_DERIVED_STATUSES | {
    "column_evidence", "llm", "reviewed_link", "reviewed_unlinked", "column_repeat", BASKETBALL_GUARD_STATUS,
}
DIRECT_ARTICLE_EVIDENCE = {"title", "redirect", "redirect_title", "section", "wikidata"}
DIRECT_LINK_EVIDENCE = DIRECT_ARTICLE_EVIDENCE | {
    "repaired_title", "repaired_section", FAMILY_SECTION_ACTOR_STATUS, TEMPLATE_POSITION_STATUS, EXPANDED_PIPE_STATUS,
    BASKETBALL_GUARD_STATUS,
}
CRATER_TYPES = {"Q55818", "Q1348589"}


def _cta_threshold(rows):
    return min(1.0, 0.6 + 0.4 / max(rows - 2, 1))


class TableAnnotator:
    """Produce cell annotations and column types for one Wikipedia edition."""

    def __init__(self, index, wiki, catalog=None, disambiguator=None, *, wikipedia_title_conflicts=()):
        self.index = index
        self.wiki = wiki
        self.language = language_for_wiki(wiki)
        self.catalog = catalog
        self.disambiguator = disambiguator
        self.wikipedia_title_conflicts = wikipedia_title_conflicts
        self.generic_types = index.common_types()
        self._has_item = lru_cache(maxsize=16384)(index.has_item)
        self._types = lru_cache(maxsize=16384)(index.types)
        self._parents = lru_cache(maxsize=16384)(index.parents)
        self._ancestors = lru_cache(maxsize=4096)(self._find_ancestors)
        self._expanded_types = lru_cache(maxsize=16384)(self._expand_types)
        self._match = lru_cache(maxsize=32768)(self._find_matches)
        self._section_items = lru_cache(maxsize=4096)(self._find_section_items)
        redirect_fragment = getattr(catalog, "redirect_fragment", None) if catalog and catalog.complete else None
        self._redirect_fragment = lru_cache(maxsize=32768)(redirect_fragment) if redirect_fragment is not None else None
        self._rugby_position_items = lru_cache(maxsize=32)(self._find_rugby_position_items)
        self._canonical_item = lru_cache(maxsize=1024)(self._find_canonical_item)
        self._country_title = lru_cache(maxsize=1024)(self._resolve_country_title)
        self._topic_countries = (lru_cache(maxsize=1024)(lambda item: index._objects(item, 17))
                                 if wiki == "enwiki" and catalog and catalog.complete else None)
        self._origins = lru_cache(maxsize=4096)(index.countries_of_origin) if catalog else None
        self._home_venues = lru_cache(maxsize=4096)(index.home_venues) if catalog else None
        self._territories = lru_cache(maxsize=4096)(index.administrative_territories) if catalog else None
        if self.wiki == "enwiki":
            self._industries = lru_cache(maxsize=4096)(lambda item: index.industries(item))
            self._names = lru_cache(maxsize=1024)(lambda item: index.names(item, self.language))
            self._occupations = lru_cache(maxsize=8192)(lambda item: index.occupations(item))
            self._film_languages = lru_cache(maxsize=8192)(lambda item: index.film_languages(item))
            self._film_composers = lru_cache(maxsize=8192)(lambda item: index.film_composers(item))
            self._labels = lru_cache(maxsize=1024)(lambda value: index.label_candidates(self.language, value))
            self._is_film = lru_cache(maxsize=8192)(self._is_film_mention)
            self._film_series = lru_cache(maxsize=4096)(self._find_film_series)
            self._film_titles = lru_cache(maxsize=4096)(lambda label: index.film_title_candidates(wiki, label))

    def _find_matches(self, link):
        if not link:
            return (), "unlinked"
        direct = DIRECT_ITEM.fullmatch(link)
        if direct:
            item = direct[1].upper()
            return ((item,), "wikidata") if self.index.has_item(item) else ((), "unresolved")
        source = title_key(link, link=True)
        if not source:
            return (), "unresolved"
        terminal, exists = self.catalog.resolve(source) if self.catalog else (source, False)
        if not terminal:
            return (), "unresolved"
        # A sitelink from a different snapshot can refer to an absent article.
        if self.catalog and self.catalog.complete and not exists:
            if ":" in source or source in self.wikipedia_title_conflicts:
                return (), "unresolved"
            return (), "nil"
        candidates = self.index.title(self.wiki, terminal, normalized=True)
        if exists and source != terminal:
            specific = self.index.intentional_redirect(self.wiki, source)
            if specific:
                return specific, "redirect_title"
            source_items = self.index.title(self.wiki, source, normalized=True)
            if len(source_items) == 1 and source_items[0] not in candidates:
                if source_items[0] in self.index.label_candidates(self.language, source):
                    return source_items, "redirect_title"
        if candidates:
            method = "redirect" if source != terminal else "title"
            return candidates, method
        if exists:
            return self.index.label_candidates(self.language, terminal), "label"
        return (), "unresolved"

    def _find_section_items(self, title, anchor):
        if not (title and anchor and self.catalog):
            return ()
        terminal, exists = self.catalog.resolve(title)
        if not exists:
            return ()
        items = []
        for redirect in self.catalog.section_redirects(terminal, anchor):
            candidates = self.index.title(self.wiki, redirect, normalized=True)
            if len(candidates) == 1:
                item, = candidates
                label, _ = self.index.describe(item, self.language)
                items.append((item, {name_key(redirect), name_key(label)}))
        return tuple(items)

    def _is_entity_mention(self, link, text, item):
        choices = self._types(item)
        if DISAMBIGUATION_PAGE not in choices and LIST_ARTICLE not in choices:
            return True
        visible = name_key(text)
        if DISAMBIGUATION_PAGE in choices:
            return (self.language == "en" and "disambiguation" in visible
                    and item in self.index.label_candidates(self.language, visible))
        if item in self.index.label_candidates(self.language, visible):
            return True
        target = title_key(link, link=True)
        if self.catalog:
            target, _ = self.catalog.resolve(target)
        return bool(target and visible == name_key(target))

    def _find_rugby_position_items(self, name):
        items = []
        for item in self.index.label_candidates(self.language, name):
            sports = self.index.sports(item)
            types = self._types(item)
            if ((sports == (RUGBY_LEAGUE,) and POSITION in types)
                    or (RUGBY_LEAGUE_POSITION in types and sports in {(), (RUGBY_LEAGUE,)})):
                items.append(item)
        return tuple(items)

    def _exact_section_item(self, title, anchor, text):
        visible = name_key(text)
        candidates = {item for item, names in self._section_items(title, anchor) if visible in names}
        return tuple(candidates) if len(candidates) == 1 else ()

    def _section_redirect_matches(self, title, link, text, items):
        if not self._redirect_fragment or not (target := self._redirect_fragment(title)):
            return None
        destination, fragment = target
        specific = self._exact_section_item(destination, fragment, text)
        if specific and self._is_entity_mention(link, text, specific[0]):
            return specific, "section"
        visible = name_key(text)
        if not visible:
            return (), "unresolved"
        terminal, _ = self.catalog.resolve(destination)
        supported = tuple(item for item in items if visible in {
            name_key(terminal or ""), name_key(self.index.describe(item, self.language)[0]),
        })
        return (supported, "redirect") if supported else ((), "unresolved")

    def _repaired_matches(self, link, text):
        repaired = repair_wikilink(link, expand_okina=self.wiki == "enwiki")
        if not repaired:
            return None
        source, anchor = split_link(repaired)
        terminal, exists = self.catalog.resolve(source)
        if not exists:
            return ((), "unresolved") if source in self.wikipedia_title_conflicts else None
        visible_text = BIDI_MARK.sub("", text)
        if anchor:
            specific = self._exact_section_item(source, anchor, visible_text)
            if specific and self._is_entity_mention(repaired, visible_text, specific[0]):
                return specific, "repaired_section"
        items, method = self._match(repaired)
        if len(items) == 1 and method in {"title", "redirect", "redirect_title"}:
            # A redirect can bundle a separate entity under an article about a broader topic.
            if method == "redirect":
                label, _ = self.index.describe(items[0], self.language)
                corroborated = title_matches_repaired_text(link, visible_text, label, terminal,
                                                           expand_okina=self.wiki == "enwiki")
            else:
                corroborated = (title_matches_repaired_text(link, visible_text, source, terminal,
                                                            expand_okina=self.wiki == "enwiki")
                                or items[0] in self.index.label_candidates(self.language, visible_text))
            if corroborated and self._is_entity_mention(repaired, visible_text, items[0]):
                return items, "repaired_title"
        return (), "unresolved"

    def _template_matches(self, link, text, header):
        repair = template_link_repair(link, text, header)
        if repair is None:
            return None
        if repair.kind == PARTY_COLOR:
            return (), "unresolved"
        target, = repair.candidates
        source, anchor = split_link(target)
        terminal, exists = self.catalog.resolve(source)
        if not exists:
            return ((), "unresolved") if source in self.wikipedia_title_conflicts else None
        if repair.corroborated and terminal == source and not anchor:
            candidates = self.index.title(self.wiki, source, normalized=True)
            if len(candidates) == 1 and not {DISAMBIGUATION_PAGE, LIST_ARTICLE}.intersection(self._types(candidates[0])):
                return candidates, TEMPLATE_POSITION_STATUS
        return (), "unresolved"

    def _literal_title_matches(self, link, text, header):
        expansion = expand_title_template(link)
        if expansion is None:
            return None
        terminal, exists = self.catalog.resolve(expansion.link)
        if not exists:
            return ((), "unresolved") if expansion.link in self.wikipedia_title_conflicts else None
        items, method = self._match(expansion.link)
        if len(items) != 1 or method not in {"title", "redirect"}:
            return (), "unresolved"
        item, = items
        name, _ = self.index.describe(item, self.language)
        role = name_key(header)
        if role in {"address", "listing name"} and expansion.partial_address(name):
            return (), "unresolved"
        if role == "crater" and not CRATER_TYPES.intersection(self._types(item)):
            return (), "unresolved"
        qualifier = " (crater)" if role == "crater" else ""
        visible = expansion.matches_visible(text, qualifier=qualifier)
        if method == "title":
            corroborated = visible or bool(name_key(text)) and name_key(text) == name_key(name)
        else:
            corroborated = visible and expansion.matches_terminal(terminal, qualifier=qualifier)
        if corroborated and self._is_entity_mention(expansion.link, text, item):
            return items, "repaired_title"
        return (), "unresolved"

    def _visible_matches(self, link, text, header="", source_title="", *, guard_heading=""):
        if source_title and text and link.startswith(("#", "%23")):
            target = source_title + link
            _, anchor = split_link(link)
            host = title_key(source_title)
            items = self._exact_section_item(host, anchor, text)
            if items and self._is_entity_mention(target, text, items[0]):
                return items, "section"
            if self.wiki == "enwiki" and self.catalog and self.catalog.complete and not items:
                work = book_section_item(
                    header, text, anchor, self._section_items(host, anchor),
                    series=lambda: self._canonical_item(host), types=self._types, part_of_series=self.index.part_of_series,
                )
                if work and self._is_entity_mention(target, text, work):
                    return (work,), BOOK_SECTION_STATUS
            return (), "unresolved"
        items, method = self._match(link)
        if method == "nil":
            repaired = self._repaired_matches(link, text)
            if repaired is not None:
                return repaired
            if self.wiki == "enwiki" and link.startswith("{{"):
                expanded = self._template_matches(link, text, header)
                if expanded is not None:
                    return expanded
            if self.wiki == "enwiki" and "{{" in link:
                literal = self._literal_title_matches(link, text, header)
                if literal is not None:
                    return literal
        if method in {"wikidata", "nil", "unresolved", "unlinked"}:
            return items, method
        title, anchor = split_link(link) if method in {"redirect", "label"} or "#" in link or "%23" in link else ("", "")
        if (self.wiki == "enwiki" and self._redirect_fragment and text.strip() == "G"
                and title == "Guard (basketball)" and title not in self.wikipedia_title_conflicts
                and (guard := basketball_guard_item(
                    guard_heading or header, text, link,
                    exact_sitelinks=lambda value: self.index.title(self.wiki, value, normalized=True),
                    section_redirect=self._redirect_fragment, types=self._types, sports=self.index.sports,
                ))):
            return (guard,), BASKETBALL_GUARD_STATUS
        if method == "redirect" and not anchor:
            section_redirect = self._section_redirect_matches(title, link, text, items)
            if section_redirect is not None:
                items, method = section_redirect
        if text and method != "redirect_title" and anchor:
            specific = self._exact_section_item(title, anchor, text)
            if specific:
                items, method = specific, "section"
            elif self.wiki == "enwiki" and by_election_self_navigation(header, text, source_title, title, anchor):
                return (), "unresolved"
            elif (self.wiki == "enwiki" and self.catalog and self.catalog.complete and len(items) == 1
                  and method in {"title", "redirect"}
                  and (actor := actor_family_section_item(
                      header, text, anchor, items[0], types=self._types, occupations=self._occupations,
                      exact_redirects=lambda: self.catalog.section_redirects(self.catalog.resolve(title)[0] or "", anchor),
                      label_candidates=self._labels,
                      label=lambda candidate: self.index.describe(candidate, self.language)[0],
                  )) is not None):
                return ((actor,), FAMILY_SECTION_ACTOR_STATUS) if actor else ((), "unresolved")
            elif self.wiki == "enwiki" and items == (RUGBY_LEAGUE_POSITION,):
                role = position_label(text, header, anchor)
                if role is not None:
                    candidates = self._rugby_position_items(role) if role else ()
                    return (candidates, "section_role") if len(candidates) == 1 else ((), "unresolved")
        if not items:
            return items, method
        if (anchor and len(items) == 1 and method in {"title", "redirect"}
                and self.wiki == "enwiki" and self.catalog and self.catalog.complete):
            article, = items
            anchor_role = name_key(header)
            if anchor_role in {"film", "album", "soundtrack"} and soundtrack_album_uses_film_link(
                    header, text, link, article, types=self._types):
                return (), "unresolved"
            if anchor_role == "destination" and (venue := municipal_venue_item(
                header, text, link, article, label_candidates=self._labels,
                label=lambda item: self.index.describe(item, self.language)[0],
                types=self._types, territories=self._territories,
                municipal_parts=lambda item: self.index._objects(item, 150),
            )):
                return (venue,), MUNICIPAL_VENUE_STATUS
        if (method == "redirect" and len(items) == 1 and self.wiki == "enwiki" and self.catalog and self.catalog.complete
                and california_member_district_redirect(
                    header, text, source_title, title, anchor, items[0],
                    resolve=self.catalog.resolve, types=self._types, names=self._names,
                )):
            return (), "unresolved"
        if (anchor and len(items) == 1 and method in {"title", "redirect"} and self.wiki == "enwiki"
                and self.catalog and self.catalog.complete and name_key(header) in COMPETITION_PHASE_HEADINGS
                and is_linked_competition_phase(
                    text, title, anchor, items[0], source_match=lambda: self._match(source_title),
                    types=self._types, sports=self.index.sports, names=self._names, claims=self.index._objects,
                    resolve=self.catalog.resolve, label=lambda item: self.index.describe(item, self.language)[0],
                )):
            return (), "unresolved"
        if (header.strip().casefold() == "perpetrator" and self.wiki == "enwiki" and self.catalog
                and self.catalog.complete and len(items) == 1 and method in {"title", "redirect", "redirect_title"}):
            actor = perpetrator_mention(
                header, text, items[0], hierarchy=lambda item: self._all_types(self._types(item), CTA_MAX_PARENT_HOPS),
                types=self._types, perpetrators=lambda item: self.index._objects(item, 8031),
                names=lambda item: self.index.names(item, self.language),
            )
            if actor is not None:
                return ((actor,), PERPETRATOR_STATUS) if actor else ((), "unresolved")
        if self._topic_countries is not None and len(items) == 1 and name_key(header) in {"country", "state"}:
            subject, = items
            topic_link = (method in {"title", "redirect"} or method == "label" and not anchor
                          and self._resolve_country_topic(title) == (title, True)
                          and name_key(self.index.describe(subject, self.language)[0]) == name_key(title))
            if topic_link and (jurisdiction := jurisdiction_topic_item(
                header, text, link, subject, resolve_topic=self._resolve_country_topic, canonical_place=self._country_title,
                types=self._types, countries=self._topic_countries, jurisdictions=lambda item: self.index._objects(item, 1001),
            )):
                return (jurisdiction[0],), jurisdiction[1]
            if method in {"title", "redirect"} and name_key(header) == "country":
                country = country_topic_item(
                    header, text, link, subject, resolve_topic=self._resolve_country_topic, canonical_country=self._country_title,
                    countries=self._topic_countries,
                    is_country=lambda item: "Q6256" in self._all_types(self._types(item), CTA_MAX_PARENT_HOPS),
                )
                if country:
                    return (country,), COUNTRY_TOPIC_STATUS
        supported = tuple(item for item in items if self._is_entity_mention(link, text, item))
        if self.wiki == "enwiki":
            role = header.strip().casefold()
            if role == "foundation":
                supported = tuple(item for item in supported if not monastic_foundation_conflicts(
                    source_title, header, text, item,
                    label=lambda candidate: self.index.describe(candidate, self.language)[0], types=self._types,
                ))
            elif method == "redirect" and role in VENUE_ROLES:
                supported = tuple(item for item in supported if not venue_redirect_conflicts(
                    method, header, link, item,
                    hierarchy=lambda candidate: self._all_types(self._types(candidate), CTA_MAX_PARENT_HOPS),
                ))
            elif method == "redirect" and role == "by-election" and len(supported) == 1:
                item, = supported
                if by_election_district_redirect(
                        header, text, title, anchor, method,
                        hierarchy=self._all_types(self._types(item), CTA_MAX_PARENT_HOPS)):
                    return (), "unresolved"
        return (supported, method) if supported else ((), "unresolved")

    def _magic_pipe_release_item(self, repair, release):
        if (release is None or not self.catalog or not self.catalog.complete
                or repair.title in self.wikipedia_title_conflicts or not self.catalog.resolve(repair.title)[1]):
            return ()
        platform = self._canonical_item(title_key(release.platform_title))
        if not platform:
            return ()
        platform_names = self.index.names(platform, self.language)
        candidates = []
        for item in self._labels(repair.alias):
            if platform not in self.index._objects(item, 400):
                continue
            label, _ = self.index.describe(item, self.language)
            publishers = (name for publisher in self.index._objects(item, 123)
                          for name in self.index.names(publisher, self.language))
            if magic_pipe_release_matches(repair, release, label=label, types=self._types(item),
                                          platform_names=platform_names, publisher_names=publishers, on_platform=True):
                candidates.append(item)
        return tuple(candidates) if len(candidates) == 1 else ()

    def _magic_pipe_match(self, repair, role, release=None):
        items, method = self._match(repair.title)
        if method == "nil":
            return (), method
        if role and len(items) == 1:
            item, = items
            name, _ = self.index.describe(item, self.language)
            occupations = self._occupations(item) if role == "racing_driver" else ()
            if magic_pipe_matches(repair, role, method=method, types=self._types(item),
                                  names=(name,) if name else (), occupations=occupations):
                return items, EXPANDED_PIPE_STATUS
        if candidate := self._magic_pipe_release_item(repair, release):
            return candidate, PIPE_GAME_RELEASE_STATUS
        return (), "unresolved"

    def _table_matches(self, table, content, source_links, headers, source_title):
        resolved = []
        tokenizer = None
        offset = len(table["header"])
        roles = tuple(map(name_key, headers)) if self.wiki == "enwiki" else ()
        personal_results = roles[:2] == ("year", "age")
        athletics_results = roles == ATHLETICS_RESULT_ROLES
        season_results = roles == SEASON_RESULT_ROLES
        has_perpetrators = "perpetrator" in roles
        tournament_years = tournament_result_columns(roles)
        sport, sport_years = annual_sport_result_columns(roles, content, source_links) if roles else ("", {})
        calendar_host, calendar_columns = olympic_calendar_columns(table["header"], source_title) if roles else ("", set())
        guard_headings = basketball_guard_headings(table["header"]) if self._redirect_fragment and roles else ()
        cycling_race = ""
        if self.catalog and self.catalog.complete and CYCLING_POSITION_HEADINGS.intersection(roles):
            source = name_key(source_title)
            if source.startswith(CYCLING_ROSTER_PREFIX):
                cycling_race = source.removeprefix(CYCLING_ROSTER_PREFIX)
        job_headings = {}
        if self.wiki == "enwiki" and self.catalog and self.catalog.complete and table["header"]:
            nonempty_header = headers if any(roles) else next(
                (row for row in reversed(table["header"]) if any(value.strip() for value in row)), (),
            )
            job_headings = {column: value for column, value in enumerate(nonempty_header)
                            if name_key(value) in OCCUPATION_HEADINGS}
        party_colors = {}
        if "party" in roles and self.catalog and self.catalog.complete:
            party_colors = election_party_mentions(
                table["header"], source_title, content, source_links,
                canonical_party=lambda title: (item if (item := self._canonical_item(title))
                                               and POLITICAL_PARTY in self._types(item) else ""),
            )
        for row, (links, values) in enumerate(zip(source_links, content), offset):
            matches = []
            olympic_year = values[0].strip() if personal_results else ""
            if olympic_year and not OLYMPIC_EDITION.fullmatch(olympic_year):
                olympic_year = ""
            for col, (link, text, header) in enumerate(zip(links, values, headers)):
                if link and (has_perpetrators or olympic_year) and is_linked_non_entity_value(
                        link, text, roles[col], olympic_year):
                    matches.append(((), "unresolved"))
                    continue
                repair = (recover_magic_pipe_link(link, text, allow_restored=True)
                          if self.wiki == "enwiki" and "{{!}}" in link else None)
                if repair is None:
                    guard_heading = guard_headings[col] if guard_headings and text.strip() == "G" else ""
                    match = self._visible_matches(link, text, header, source_title, guard_heading=guard_heading)
                    if (cycling_race and roles[col] in CYCLING_POSITION_HEADINGS and match[1] in {"title", "redirect"}
                            and is_linked_cycling_result(text, link, cycling_race)):
                        match = (), "unresolved"
                    if (col in tournament_years and match[1] in {"title", "redirect"}
                            and is_linked_tournament_result(text, link, links[0], tournament_years[col])):
                        match = (), "unresolved"
                    if (col in sport_years and len(match[0]) == len(matches[0][0]) == 1
                            and {match[1], matches[0][1]} <= {"title", "redirect"}
                            and is_linked_annual_sport_result(
                                text, link, sport_years[col], sport, matches[0][0][0], match[0][0],
                                types=self._types, sports=self.index.sports,
                            )):
                        match = (), "unresolved"
                    if (col in calendar_columns and len(match[0]) == len(matches[0][0]) == 1
                            and {match[1], matches[0][1]} <= {"title", "redirect"}
                            and is_linked_olympic_calendar_mark(
                                text, link, links[0], calendar_host,
                                belongs_to_sport=lambda: matches[0][0][0] in self.index._objects(match[0][0], 361),
                            )):
                        match = (), "unresolved"
                    if (season_results and col == 1 and match[1] == matches[0][1] == "title"
                            and len(match[0]) == 1 and match[0] == matches[0][0]
                            and not self.index.sports(match[0][0])
                            and is_linked_round_of_season(text, link, links[0], self._types(match[0][0]))):
                        match = (), "unresolved"
                    if (athletics_results and col == 4 and len(match[0]) == len(matches[1][0]) == 1
                            and {match[1], matches[1][1]} <= DIRECT_ARTICLE_EVIDENCE
                            and is_linked_athletics_result(
                                values, links, match[0][0], matches[1][0][0],
                                types=lambda item: self._all_types(self._types(item), CTA_MAX_PARENT_HOPS),
                                sports=self.index.sports, part_of=lambda item: self.index._objects(item, 361),
                                names=self._names,
                            )):
                        match = (), "unresolved"
                    if (col in job_headings and len(match[0]) == 1 and match[1] in {"title", "redirect"}
                            and not split_link(link)[1]):
                        occupation = occupation_mention(
                            job_headings[col], text, match[0][0], names=self._names,
                            hierarchy=lambda item: self._all_types(self._types(item), CTA_MAX_PARENT_HOPS),
                            canonical_item=self._canonical_item, types=self._types,
                            label=lambda item: self.index.describe(item, self.language)[0],
                        )
                        if occupation:
                            match = (occupation,), OCCUPATION_TITLE_STATUS
                    if party_colors and match == ((), "unresolved") and (item := party_colors.get((row - offset, col))):
                        match = (item,), ELECTION_PARTY_STATUS
                    matches.append(match)
                    continue
                if text != repair.alias:
                    if tokenizer is None:
                        tokenizer = Tokenizer()
                    values[col] = repair.alias
                    table["cell_types"][row][col] = tokenizer.GetType(repair.alias)
                role = magic_pipe_role(table["header"], col, source_title)
                release = magic_pipe_release_row(table["header"], col, source_title, values) if role == "video_game" else None
                matches.append(self._magic_pipe_match(repair, role, release))
            resolved.append(matches)
        if tokenizer is not None:
            rebuild_cells(table)
            classify_columns(table, self.language)
        return resolved

    def _find_ancestors(self, item, max_hops):
        visited = {item}
        frontier = {item}
        hops = 0
        while frontier and (max_hops is None or hops < max_hops):
            frontier = {parent for child in frontier for parent in self._parents(child)} - visited
            visited.update(frontier)
            hops += 1
        visited.remove(item)
        return frozenset(visited)

    def _all_types(self, types, max_hops=None):
        return self._expanded_types(tuple(types), max_hops)

    def _expand_types(self, types, max_hops):
        return frozenset(types).union(*(self._ancestors(item, max_hops) for item in types))

    def _is_film_mention(self, item):
        kinds = self._all_types(self._types(item), CTA_MAX_PARENT_HOPS)
        return FILM in kinds and MUSIC_VIDEO not in kinds

    def _find_film_series(self, item):
        return tuple(series for series in self.index.part_of_series(item)
                     if FILM_SERIES in self._all_types(self._types(series), CTA_MAX_PARENT_HOPS))

    def _choose_item(self, candidates, context):
        scores = [
            (sum(context[kind] for kind in self._all_types(self._types(item))), item)
            for item in candidates
        ]
        best_score = max(score for score, _ in scores)
        best = [item for score, item in scores if score == best_score]
        return best[0] if best_score and len(best) == 1 else ""

    def _column_types(self, types, *, items=()):
        # Count each ancestor once per cell, even when several direct types share it.
        counts = Counter(kind for cell in types for kind in self._all_types(cell, CTA_MAX_PARENT_HOPS))
        denominator = len(types)
        # A statement can reference an item omitted from this Wikidata snapshot.
        # Keep the original cell types, but only publish classes the index contains.
        coverage = [(kind, count / denominator) for kind, count in counts.items() if self._has_item(kind)]
        coverage.sort(key=lambda pair: (len(self._ancestors(pair[0], None)), pair[1], -entity_number(pair[0])))
        threshold = _cta_threshold(denominator)
        eligible = [pair for pair in reversed(coverage) if pair[1] >= threshold]
        if eligible and items:
            known = [(item, cell) for item, cell in zip(items, types) if item and item != "NIL"]
            distinct = dict(known)
            if 3 <= len(distinct) < len(known):
                # Repeated values, including expanded rowspans, are one entity.
                distinct_counts = Counter(kind for cell in distinct.values()
                                          for kind in self._all_types(cell, CTA_MAX_PARENT_HOPS))
                eligible = [pair for pair in eligible if 2 * distinct_counts[pair[0]] >= len(distinct)]
        direct = {kind for cell in types for kind in cell}
        directly_attested = (pair for pair in eligible if pair[0] in direct)
        best, _ = max(directly_attested, key=lambda pair: pair[1], default=next(iter(eligible), ("", 0)))
        return coverage, self._refine_column_type(best, eligible, counts, types)

    def _refine_column_type(self, best, eligible, counts, types):
        if not best:
            return best
        more_specific = {kind for kind, _ in eligible if kind != best and counts[kind] >= counts[best]
                         and best in self._ancestors(kind, None) and kind not in self._ancestors(best, None)}
        if not more_specific:
            return best
        same_evidence = more_specific.copy()
        for cell in types:
            supported = self._all_types(cell, CTA_MAX_PARENT_HOPS)
            if best in supported:
                same_evidence.intersection_update(supported)
            if not same_evidence:
                return best
        generic = {parent for kind in same_evidence for parent in self._ancestors(kind, None)}
        strictest = same_evidence - generic
        return next(iter(strictest)) if len(strictest) == 1 else best

    def _select_column_type(self, text, items, types):
        summary = self._column_types(types, items=items)
        if summary[1] or len({item for item, kinds in zip(items, types) if kinds}) < 3:
            return summary
        filled = [(item, kinds) for cell, item, kinds in zip(text, items, types)
                  if item or cell.strip().casefold() not in CTA_MISSING_VALUES]
        if len(filled) == len(types):
            return summary
        filled_items, filled_types = zip(*filled)
        candidate = self._column_types(filled_types, items=filled_items)
        kind = candidate[1]
        if not kind:
            return summary
        confirmed = set()
        for cell, item, kinds in zip(text, items, types):
            if (item in confirmed or not any(char.isalpha() for char in cell)
                    or kind not in self._all_types(kinds, CTA_MAX_PARENT_HOPS)):
                continue
            if item in self.index.label_candidates(self.language, cell):
                confirmed.add(item)
                if len(confirmed) == 3:
                    return candidate
        return summary

    def _find_canonical_item(self, title):
        terminal, exists = self.catalog.resolve(title)
        if not exists or terminal != title or title in self.wikipedia_title_conflicts:
            return ""
        candidates = self.index.title(self.wiki, title, normalized=True)
        if len(candidates) == 1 and not {LIST_ARTICLE, DISAMBIGUATION_PAGE}.intersection(self._types(candidates[0])):
            return candidates[0]
        return ""

    def _resolve_country_title(self, text):
        title = title_key(text)
        if not title or title in self.wikipedia_title_conflicts:
            return ""
        terminal, exists = self.catalog.resolve(title)
        return self._canonical_item(terminal) if exists else ""

    def _resolve_country_topic(self, title):
        terminal, exists = self.catalog.resolve(title)
        if (title in self.wikipedia_title_conflicts or terminal in self.wikipedia_title_conflicts
                or (self._redirect_fragment and self._redirect_fragment(title))):
            return terminal, False
        return terminal, exists

    def _infer_origins(self, table, text, entities, types, statuses):
        if self.wiki != "enwiki" or not self.catalog or not table["header"]:
            return 0
        origins = [column for column, value in enumerate(table["header"][-1])
                   if value.strip().casefold() == "country of origin"]
        if len(origins) != 1:
            return 0
        origin, = origins
        subjects = [column for column in table.get("target_col", ()) if column != origin]
        if len(subjects) != 1:
            return 0
        subject, = subjects
        recovered = 0
        for values, items, kinds, methods in zip(text, entities, types, statuses):
            if not values[origin] or methods[origin] != "unlinked" or methods[subject] not in DIRECT_LINK_EVIDENCE:
                continue
            claim = self._origins(items[subject])
            if len(claim) != 1:
                continue
            candidate = self._canonical_item(title_key(values[origin]))
            if candidate != claim[0]:
                continue
            items[origin] = candidate
            kinds[origin] = list(self._types(candidate))
            methods[origin] = ORIGIN_STATUS
            recovered += 1
        return recovered

    def annotate_page(self, tables, min_links=3):
        """Annotate the tables of one source page in their original order."""
        annotated = []
        for name, table in tables:
            if result := self.annotate(table, min_links):
                annotated.append((name, result))
        if self.wiki == "enwiki" and len(annotated) > 1:
            by_name = dict(annotated)
            refinements = refine_sibling_composer_types(
                annotated, label_candidates=self._labels, types=self._types, ancestors=self._ancestors,
                film_composers=self._film_composers, occupations=self._occupations, direct_evidence=DIRECT_LINK_EVIDENCE,
                row_threshold=_cta_threshold,
            )
            for name, column, composer in refinements:
                label, _ = composer
                if not self._has_item(label):
                    continue
                data = by_name[name]
                data["col_type_perfect"][column] = label
                old_types = data["col_types"][column]
                data["col_types"][column] = [entry for entry in old_types if entry[0] != label] + [composer]
                data.setdefault("col_type_basis", {})[str(column)] = "P86_sibling"
                if not old_types:
                    data["stats"]["tot_cols_with_types"] += 1
                domain_count = sum(map(bool, data["col_type_perfect"]))
                data["single_domain"] = domain_count <= 2
                data["stats"].update(found_perfect_types=domain_count, count_single_domain=int(data["single_domain"]),
                                     count_multi_domain=int(not data["single_domain"]))
        return annotated

    def annotate(self, table, min_links=3):
        table = remove_result_navigation(remove_campaign_navigation(table))
        header_count = len(table["header"])
        text_rows = body(table, "text")
        # Older filtered tables may have a column that exposes the expected Wikidata identifiers.
        columns = [column for column, values in enumerate(zip(*text_rows))
                   if not is_identifier_column(values)]
        if not columns:
            return None
        keep = list(range(header_count))
        for row, (text, links) in enumerate(zip(text_rows, body(table, "link")), header_count):
            if not any(DIRECT_ITEM.fullmatch(links[column]) and VISIBLE_ITEM.search(text[column])
                       for column in columns):
                keep.append(row)
        if len(keep) == header_count:
            return None
        if len(keep) != len(table["text"]) or len(columns) != len(table["text"][0]):
            table = project_table(table, keep, columns)
            classify_columns(table, self.language)
        for column in range(len(columns)):
            table["tags"].get(str(column), {}).pop("nil_present", None)
        columns = range(len(columns))
        content = body(table, "text")
        source_links = body(table, "link")
        headers = table["header"][-1] if header_count else ("",) * len(columns)
        source_title = table.get("source", {}).get("title", "")
        matches = self._table_matches(table, content, source_links, headers, source_title)
        context_columns = {
            column for row in matches for column, (candidates, method) in enumerate(row)
            if candidates and (len(candidates) > 1 or method == "label")
        }
        context = {column: Counter() for column in context_columns}
        examples = {column: [] for column in context_columns} if self.disambiguator else {}
        # Build evidence only for columns that need to disambiguate a cell.
        for column, counts in context.items():
            for row_index, row in enumerate(matches):
                candidates, method = row[column]
                if len(candidates) == 1 and method != "label" and method not in PROPERTY_DERIVED_STATUSES:
                    counts.update(self._all_types(self._types(candidates[0])))
                    if examples and len(examples[column]) < 4:
                        examples[column].append(f"{content[row_index][column]} ({candidates[0]})")

        entities, types, statuses = [], [], []
        linked, found, typed = 0, 0, 0
        # Older custom resolvers only exposed choose() and MAX_CANDIDATES.
        by_rules = getattr(self.disambiguator, "status", None) == "column_evidence"
        attempts = accepted = 0
        game_release_inferences = perpetrator_inferences = party_color_inferences = 0
        jurisdiction_topic_recoveries = 0
        municipal_venue_recoveries = 0
        basketball_guard_recoveries = 0
        for row_index, row in enumerate(matches):
            entity_row, type_row, status_row = [], [], []
            for column, (candidates, method) in enumerate(row):
                item, status = "", method
                if method != "unlinked":
                    linked += 1
                if len(candidates) == 1 and method != "label":
                    item = candidates[0]
                    game_release_inferences += method == PIPE_GAME_RELEASE_STATUS
                    perpetrator_inferences += method == PERPETRATOR_STATUS
                    party_color_inferences += method == ELECTION_PARTY_STATUS
                    jurisdiction_topic_recoveries += method in JURISDICTION_TOPIC_STATUSES
                    municipal_venue_recoveries += method == MUNICIPAL_VENUE_STATUS
                    basketball_guard_recoveries += method == BASKETBALL_GUARD_STATUS
                elif candidates:
                    item = self._choose_item(candidates, context[column])
                    status = "context" if item else "unresolved"
                    if (not item and self.disambiguator
                            and 1 < len(candidates) <= self.disambiguator.MAX_CANDIDATES):
                        attempts += 1
                        header = " ".join(line[column] for line in table["header"])
                        item = self.disambiguator.choose(candidates, content[row_index][column], header,
                                                        table.get("caption", ""), examples[column])
                        if item:
                            status = "column_evidence" if by_rules else "llm"
                            accepted += 1
                elif method == "nil":
                    item = "NIL"
                    table["tags"].setdefault(str(column), {})["nil_present"] = True
                elif method == "label":
                    status = "unresolved"
                item_types = self._types(item) if entity_number(item) is not None else ()
                found += entity_number(item) is not None
                typed += bool(item_types)
                entity_row.append(item)
                type_row.append(list(item_types))
                status_row.append(status)
            entities.append(entity_row)
            types.append(type_row)
            statuses.append(status_row)
        if self.wiki == "enwiki" and apply_direct_identities(table, self.index, entities, types, statuses):
            # Identity decisions precede filtering, class votes and CPA.
            found = sum(entity_number(item) is not None for row in entities for item in row)
            typed = sum(bool(kinds) for row in types for kinds in row)
        if max(link_counts(entities), default=0) < min_links:
            return None
        industry_disambiguations = 0
        if self.wiki == "enwiki":
            corrections = industry_mentions(table, entities, statuses, direct_evidence=DIRECT_LINK_EVIDENCE,
                                            industries=self._industries, types=self._types, names=self._names)
            for row, column, item in corrections:
                entities[row][column] = item
                types[row][column] = list(self._types(item))
                statuses[row][column] = INDUSTRY_STATUS
                industry_disambiguations += 1
        summaries = []
        type_basis = {}
        row_threshold = _cta_threshold(len(content))
        for column, (header, text, links, items, column_types, column_statuses) in enumerate(
                zip(headers, zip(*content), zip(*source_links), zip(*entities), zip(*types), zip(*statuses))):
            type_evidence = year_type_evidence(header, text, links, items, column_types)
            if self.wiki == "enwiki":
                type_evidence = navigation_type_evidence(headers, column, content, links, type_evidence, column_statuses)
            if BASKETBALL_GUARD_STATUS in column_statuses:
                type_evidence = tuple(
                    (*kinds, BASKETBALL_POSITION_TYPE)
                    if kinds and method == BASKETBALL_GUARD_STATUS and BASKETBALL_POSITION_TYPE in self._parents(item)
                    else kinds for item, kinds, method in zip(items, type_evidence, column_statuses)
                )
            coverage, best = self._select_column_type(text, items, type_evidence)
            if self.wiki == "enwiki":
                if (location := refine_repeated_location_type(
                    header, best, text, links, items, column_types, column_statuses,
                    hierarchy=lambda kinds: self._all_types(kinds, CTA_MAX_PARENT_HOPS),
                )) and self._has_item(location):
                    best = location
                venue = refined_venue_type(
                    header, best, items, column_types, column_statuses, ancestors=self._ancestors,
                    direct_evidence=DIRECT_ARTICLE_EVIDENCE, row_threshold=row_threshold,
                )
                if venue and self._has_item(venue[0]):
                    best, _ = venue
                actor = refine_actor_type(header, best, items, occupations=self._occupations, ancestors=self._ancestors,
                                          row_threshold=row_threshold)
                if actor and self._has_item(actor[0]):
                    best, _ = actor
                    coverage = [entry for entry in coverage if entry[0] != best] + [actor]
                    type_basis[str(column)] = "P106"
                if self.catalog and self.catalog.complete and (driver := refine_driver_type(
                    headers, column, best, text, links, items, column_statuses, source_title=source_title,
                    canonical_item=self._canonical_item, types=self._types, sports=self.index.sports,
                    occupations=self._occupations, ancestors=self._ancestors, row_threshold=row_threshold,
                )) and self._has_item(driver[0]):
                    best, _ = driver
                    coverage = [entry for entry in coverage if entry[0] != best] + [driver]
                    type_basis[str(column)] = "P106_driver"
                language = refine_language_type(
                    headers, column, best, content, entities, statuses, label_candidates=self._labels,
                    types=self._types, ancestors=self._ancestors, film_languages=self._film_languages,
                    direct_evidence=DIRECT_LINK_EVIDENCE, row_threshold=row_threshold,
                )
                if language and self._has_item(language[0]):
                    best, _ = language
                    coverage = [entry for entry in coverage if entry[0] != best] + [language]
                    type_basis[str(column)] = "P364"
                composer = refine_composer_type(
                    headers, column, best, content, entities, statuses, label_candidates=self._labels,
                    types=self._types, ancestors=self._ancestors, film_composers=self._film_composers,
                    occupations=self._occupations, direct_evidence=DIRECT_LINK_EVIDENCE, row_threshold=row_threshold,
                )
                if composer and self._has_item(composer[0]):
                    best, _ = composer
                    coverage = [entry for entry in coverage if entry[0] != best] + [composer]
                    type_basis[str(column)] = "P86"
            summaries.append((coverage, best))
        generic = sum(kind in self.generic_types for row in types for cell in row for kind in cell)
        specific = sum(kind not in self.generic_types for row in types for cell in row for kind in cell)
        inferred = self._infer_origins(table, content, entities, types, statuses)
        if self.wiki == "enwiki":
            films = infer_film_mentions(table, entities, statuses, exact_title_candidates=self._film_titles,
                                        series=self._film_series, is_film=self._is_film,
                                        direct_evidence=DIRECT_LINK_EVIDENCE)
            for row, column, item, status in films:
                entities[row][column] = item
                types[row][column] = list(self._types(item))
                statuses[row][column] = status
                inferred += 1
        if self.wiki == "enwiki" and self.catalog:
            venues = infer_venue_mentions(table, entities, statuses, canonical_item=self._canonical_item,
                                          home_venues=self._home_venues, territories=self._territories,
                                          direct_evidence=DIRECT_LINK_EVIDENCE)
            for row, column, item, status in venues:
                entities[row][column] = item
                types[row][column] = list(self._types(item))
                statuses[row][column] = status
                inferred += 1
        table["col_types"] = [coverage for coverage, _ in summaries]
        table["col_type_perfect"] = [best for _, best in summaries]
        if type_basis:
            table["col_type_basis"] = type_basis
        else:
            table.pop("col_type_basis", None)
        table["entity"] = [["" for _ in columns] for _ in range(header_count)] + entities
        table["types"] = [[[] for _ in columns] for _ in range(header_count)] + types
        table["link_status"] = [["header" for _ in columns] for _ in range(header_count)] + statuses
        table["tags"]["header"] = bool(header_count)
        table["tags"]["caption"] = bool(table.get("caption") and table["caption"] != "None")
        domain_count = sum(bool(kind) for kind in table["col_type_perfect"])
        table["single_domain"] = domain_count <= 2
        if generic:
            table["tags"]["generic_types"] = True
        if specific:
            table["tags"]["specific_types"] = True
        table["stats"] = {
            "tot_linked_cell": linked, "tot_cells": len(entities) * len(columns),
            "entities_found": found, "entities_not_found": linked - found,
            "entities_inferred": inferred,
            "industry_disambiguations": industry_disambiguations,
            "types_found": typed, "types_not_found": linked - typed,
            "nils": sum(item == "NIL" for row in entities for item in row),
            "count_with_header": int(table["tags"]["header"]),
            "count_with_caption": int(table["tags"]["caption"]),
            "generic_types": generic, "specific_types": specific, "filtered_types": 0,
            "found_perfect_types": domain_count, "tot_cols_with_types": sum(map(bool, table["col_types"])),
            "count_single_domain": int(table["single_domain"]), "count_multi_domain": int(not table["single_domain"]),
            "llm_attempts": 0 if by_rules else attempts, "llm_links": 0 if by_rules else accepted,
        }
        if by_rules:
            table["stats"].update(column_evidence_attempts=attempts, column_evidence_links=accepted)
        if game_release_inferences:
            table["stats"]["game_release_inferences"] = game_release_inferences
        if perpetrator_inferences:
            table["stats"]["perpetrator_inferences"] = perpetrator_inferences
        if party_color_inferences:
            table["stats"]["party_color_inferences"] = party_color_inferences
        if jurisdiction_topic_recoveries:
            table["stats"]["jurisdiction_topic_recoveries"] = jurisdiction_topic_recoveries
        if municipal_venue_recoveries:
            table["stats"]["municipal_venue_recoveries"] = municipal_venue_recoveries
        if basketball_guard_recoveries:
            table["stats"]["basketball_guard_recoveries"] = basketball_guard_recoveries
        return table


class PredicateAnnotator:
    def __init__(self, index):
        self._predicates = lru_cache(maxsize=32768)(index.predicates)
        self._person_page = lru_cache(maxsize=4096)(lambda title: is_person_page(index, title))

    def annotate_table(self, table, *, wiki=None):
        entities = body(table, "entity")
        # A property-derived CEA cannot vote for its own property.
        # The generic guard abbreviation cannot vote against a player's specific position.
        if table.get("link_status"):
            entities = [
                row if CPA_EXCLUDED_STATUSES.isdisjoint(statuses) else
                [item if status not in CPA_EXCLUDED_STATUSES else "" for item, status in zip(row, statuses)]
                for row, statuses in zip(entities, body(table, "link_status"))
            ]
        source = table.get("source", {})
        language = source.get("wiki", wiki)
        properties = self.annotate(entities, header=table.get("header", ()), wiki=language,
                                   text_rows=body(table, "text") if table.get("text") else (),
                                   source_title=source.get("title", ""))
        return filter_predicates(table, properties, wiki=language)

    @staticmethod
    def _majority(votes, pair_count, *, gold_medalist=False):
        leading = votes.most_common(2)
        if leading:
            prop, support = leading[0]
            if 2 * support > pair_count and (len(leading) == 1 or support > leading[1][1]):
                return prop
            if gold_medalist and {prop for prop, count in votes.items() if count == pair_count} == {"P710", "P1346"}:
                return "P1346"
        return None

    def annotate(self, entity_rows, *, header=(), wiki=None, text_rows=(), source_title=""):
        """Infer predicates for ordered column pairs from distinct linked pairs in body rows."""
        english_header = header if wiki == "enwiki" else ()
        headings = english_header[-1] if english_header else ()
        countries = {column for column, heading in enumerate(headings) if name_key(heading) == "country"}
        timeline = repeated_timeline_heading(english_header)
        gold_medalists = olympic_gold_medalist_pairs(english_header, source_title)

        def contradicts(prop, subject, target, pairs):
            if prop == "P17" and (timeline or subject in countries and target in countries):
                # The winning edge needs a country relation between distinct items.
                return not any(head != tail and "P17" in self._predicates(head, tail) for head, tail in pairs)
            if prop == "P1346":
                return contradicts_winner(english_header, text_rows, entity_rows, subject, target,
                                          source_is_person=lambda: self._person_page(source_title),
                                          predicates=self._predicates)
            return (contradicts_property(prop, english_header, subject, target)
                    or contradicts_match_venue(prop, english_header, subject, target))

        items = (tuple(item if entity_number(item) is not None else "" for item in values)
                 for values in zip(*entity_rows))
        columns = [(column, values) for column, values in enumerate(items) if any(values)]
        annotations = {}
        for left, (column, subjects) in enumerate(columns):
            for right_column, objects in columns[left + 1:]:
                pairs = {(subject, target) for subject, target in zip(subjects, objects) if subject and target}
                if len(pairs) < 2:
                    continue
                forward, reverse = Counter(), Counter()
                for subject, target in pairs:
                    forward.update(self._predicates(subject, target))
                    reverse.update(self._predicates(target, subject))
                prop = self._majority(forward, len(pairs), gold_medalist=(column, right_column) in gold_medalists)
                if prop and not contradicts(prop, column, right_column, pairs):
                    annotations[column, right_column] = prop
                prop = self._majority(reverse, len(pairs), gold_medalist=(right_column, column) in gold_medalists)
                if prop and not contradicts(prop, right_column, column, ((tail, head) for head, tail in pairs)):
                    annotations[right_column, column] = prop
        return annotations
