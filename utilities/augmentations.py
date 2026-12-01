"""Apply opt-in changes to table text and count the cells actually changed."""

import json
import math
from pathlib import Path

from utilities.tables import rebuild_cells, refresh_column_text


COUNTERS = {
    "acronyms": ("acro_added", "cols_with_acronyms"),
    "typos": ("typos_added", "cols_with_typos"),
    "numbers": ("approx_added", "cols_with_approx"),
    "aliases": ("alias_added", "cols_with_aliases"),
}


class TableAugmenter:
    def __init__(self, settings, generator, index, language):
        self.settings = settings
        self.generator = generator
        self.index = index
        self.language = language
        self.acronyms = {}
        if settings.get("acronyms") and language == "en":
            self.acronyms = json.loads(Path(__file__).with_name("acronyms.json").read_text(encoding="utf-8"))

    def _replacement(self, kind, value, item):
        if kind == "acronyms":
            return self.acronyms.get(value.casefold(), value)
        if kind == "typos" and value:
            location = self.generator.randrange(len(value))
            choices = "abcdefghijklmnopqrstuvwxyz".replace(value[location], "")
            return value[:location] + self.generator.choice(choices) + value[location + 1:]
        if kind == "numbers":
            try:
                number = float(value)
            except ValueError:
                return value
            if math.isfinite(number):
                perturbed = number + self.generator.choice((-1, 1))
                if perturbed != number:
                    return str(perturbed)
        if kind == "aliases" and item.startswith("Q"):
            aliases = [alias for alias in self.index.aliases(item, self.language) if alias != value]
            if aliases:
                return self.generator.choice(aliases)
        return value

    def apply(self, table):
        stats = table.setdefault("stats", {})
        first_row = len(table["header"])
        total_changes = 0
        for kind, (cell_key, column_key) in COUNTERS.items():
            changed, columns = 0, set()
            probability = self.settings.get(kind, 0)
            if probability:
                for row_index, row in enumerate(table["text"][first_row:], first_row):
                    for column, value in enumerate(row):
                        column_tag = table["tags"].get(str(column), {}).get("tags", {})
                        if kind == "numbers":
                            eligible = column_tag.get("lit_type") == "NUMBER"
                        else:
                            eligible = column_tag.get("col_type") == "NE"
                        if not eligible or self.generator.randrange(100) >= probability:
                            continue
                        replacement = self._replacement(kind, value, table["entity"][row_index][column])
                        if replacement != value:
                            row[column] = replacement
                            columns.add(column)
                            changed += 1
            stats[cell_key] = changed
            stats[column_key] = len(columns)
            total_changes += changed
        if total_changes:
            rebuild_cells(table)
            refresh_column_text(table)
