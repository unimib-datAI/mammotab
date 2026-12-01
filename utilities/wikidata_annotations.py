"""Resolve Wikidata entities, infer column types, and vote for column predicates."""

from collections import Counter
from functools import lru_cache
import re

from utilities.tables import body, classify_columns, is_identifier_column, link_counts, project_table
from utilities.wikidata_index import entity_number, language_for_wiki
from utilities.wikimedia_snapshots import title_key


DIRECT_ITEM = re.compile(r":?d:(Q[0-9]+)\Z", re.IGNORECASE)
VISIBLE_ITEM = re.compile(r"\bQ[0-9]+\b")


class TableAnnotator:
    """Produce cell annotations and column types for one Wikipedia edition."""

    def __init__(self, index, wiki, catalog=None, disambiguator=None):
        self.index = index
        self.wiki = wiki
        self.language = language_for_wiki(wiki)
        self.catalog = catalog
        self.disambiguator = disambiguator
        self.generic_types = index.common_types()
        self._types = lru_cache(maxsize=16384)(index.types)
        self._ancestors = lru_cache(maxsize=4096)(self._find_ancestors)
        self._match = lru_cache(maxsize=32768)(self._find_matches)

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
        candidates = self.index.title(self.wiki, terminal, normalized=True)
        if candidates:
            method = "redirect" if source != terminal else "title"
            return candidates, method
        # A prefixed title may refer to a page outside the selected edition's article dump.
        if self.catalog and self.catalog.complete and not exists and ":" not in source:
            return (), "nil"
        if exists:
            return self.index.label_candidates(self.language, terminal), "label"
        return (), "unresolved"

    def _find_ancestors(self, item):
        ancestors = set()
        pending = list(self.index.parents(item))
        while pending:
            parent = pending.pop()
            if parent == item or parent in ancestors:
                continue
            ancestors.add(parent)
            pending.extend(self.index.parents(parent))
        return frozenset(ancestors)

    def _all_types(self, types):
        return set(types).union(*(self._ancestors(item) for item in types))

    def _choose_item(self, candidates, context):
        scores = [
            (sum(context[kind] for kind in self._all_types(self._types(item))), item)
            for item in candidates
        ]
        best_score = max(score for score, _ in scores)
        best = [item for score, item in scores if score == best_score]
        return best[0] if best_score and len(best) == 1 else ""

    def _column_types(self, types):
        # Count each ancestor once per cell, even when several direct types share it.
        counts = Counter(kind for cell in types for kind in self._all_types(cell))
        denominator = len(types)
        coverage = [(kind, count / denominator) for kind, count in counts.items()]
        coverage.sort(key=lambda pair: (len(self._ancestors(pair[0])), pair[1], -entity_number(pair[0])))
        threshold = min(1.0, 0.6 + 0.4 / max(denominator - 2, 1))
        best = next((kind for kind, fraction in reversed(coverage) if fraction >= threshold), "")
        return coverage, best

    def annotate(self, table, min_links=3):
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
        columns = range(len(columns))
        matches = [[self._match(link) for link in row] for row in body(table, "link")]
        content = body(table, "text")
        context = [Counter() for _ in columns]
        examples = [[] for _ in columns]
        # Use links resolved without context as evidence for ambiguous cells in the same column.
        for row_index, row in enumerate(matches):
            for column, (candidates, method) in enumerate(row):
                if len(candidates) == 1 and method != "label":
                    context[column].update(self._all_types(self._types(candidates[0])))
                    if self.disambiguator and len(examples[column]) < 4:
                        examples[column].append(f"{content[row_index][column]} ({candidates[0]})")

        entities, types, statuses = [], [], []
        linked, found, typed = 0, 0, 0
        llm_attempts = llm_links = 0
        for row_index, row in enumerate(matches):
            entity_row, type_row, status_row = [], [], []
            for column, (candidates, method) in enumerate(row):
                item, status = "", method
                if method != "unlinked":
                    linked += 1
                if len(candidates) == 1 and method != "label":
                    item = candidates[0]
                elif candidates:
                    item = self._choose_item(candidates, context[column])
                    status = "context" if item else "unresolved"
                    if (not item and self.disambiguator
                            and 1 < len(candidates) <= self.disambiguator.MAX_CANDIDATES):
                        llm_attempts += 1
                        header = " ".join(line[column] for line in table["header"])
                        item = self.disambiguator.choose(candidates, content[row_index][column], header,
                                                        table.get("caption", ""), examples[column])
                        if item:
                            status = "llm"
                            llm_links += 1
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
        if max(link_counts(entities), default=0) < min_links:
            return None
        summaries = [self._column_types(column) for column in zip(*types)]
        table["col_types"] = [coverage for coverage, _ in summaries]
        table["col_type_perfect"] = [best for _, best in summaries]
        table["entity"] = [["" for _ in columns] for _ in range(header_count)] + entities
        table["types"] = [[[] for _ in columns] for _ in range(header_count)] + types
        table["link_status"] = [["header" for _ in columns] for _ in range(header_count)] + statuses
        table["tags"]["header"] = bool(header_count)
        table["tags"]["caption"] = bool(table.get("caption") and table["caption"] != "None")
        domain_count = sum(bool(kind) for kind in table["col_type_perfect"])
        table["single_domain"] = domain_count <= 2
        generic = sum(kind in self.generic_types for row in types for cell in row for kind in cell)
        specific = sum(kind not in self.generic_types for row in types for cell in row for kind in cell)
        if generic:
            table["tags"]["generic_types"] = True
        if specific:
            table["tags"]["specific_types"] = True
        table["stats"] = {
            "tot_linked_cell": linked, "tot_cells": len(entities) * len(columns),
            "entities_found": found, "entities_not_found": linked - found,
            "types_found": typed, "types_not_found": linked - typed,
            "nils": sum(item == "NIL" for row in entities for item in row),
            "count_with_header": int(table["tags"]["header"]),
            "count_with_caption": int(table["tags"]["caption"]),
            "generic_types": generic, "specific_types": specific, "filtered_types": 0,
            "found_perfect_types": domain_count, "tot_cols_with_types": sum(map(bool, table["col_types"])),
            "count_single_domain": int(table["single_domain"]), "count_multi_domain": int(not table["single_domain"]),
            "llm_attempts": llm_attempts, "llm_links": llm_links,
        }
        return table


class PredicateAnnotator:
    def __init__(self, index):
        self._predicates = lru_cache(maxsize=32768)(index.predicates)

    def annotate(self, entity_rows):
        """Vote for the predicate from the left column to the right using body rows."""
        counts = {}
        for row in entity_rows:
            items = [(column, item) for column, item in enumerate(row) if entity_number(item) is not None]
            for left, (column, subject) in enumerate(items):
                for right_column, object_item in items[left + 1:]:
                    candidates = self._predicates(subject, object_item)
                    if candidates:
                        counts.setdefault((column, right_column), Counter()).update(candidates)
        return {
            pair: min(votes, key=lambda prop: (-votes[prop], entity_number(prop, "P")))
            for pair, votes in sorted(counts.items())
        }
