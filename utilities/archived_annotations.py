"""Reconcile reviewed English records without changing body coordinates."""

from utilities.identity_guards import apply_identity_guards
from utilities.tables import body, rebuild_cells, refresh_column_text, year_type_evidence
from utilities.utils import clean_cell


def restore_link_text(table, cells):
    """Use the archived wikitext when the emitted label was lost in cleanup."""
    h = len(table["header"])
    changed = []
    for row, col, original, qid, link, markup in cells:
        i = h + row
        if (table["text"][i][col], table["entity"][i][col], table["link"][i][col]) != (original, qid, link):
            raise ValueError(f"Stale cell context at {row},{col}")
        label = clean_cell(markup)
        if not label or label == original or (original and not original.endswith("]</ref>")):
            raise ValueError(f"Unable to recover an unambiguous label at {row},{col}")
        table["text"][i][col] = label
        changed.append((row, col, original, label))
    if changed:
        rebuild_cells(table)
        refresh_column_text(table)
    return changed


def _retire_types(table, columns):
    if not columns:
        return
    for column in columns:
        table["col_types"][column] = []
        table["col_type_perfect"][column] = ""
        table.get("col_type_basis", {}).pop(str(column), None)
    stats = table["stats"]
    domains = sum(map(bool, table["col_type_perfect"]))
    stats["found_perfect_types"] = domains
    stats["tot_cols_with_types"] = sum(map(bool, table["col_types"]))
    table["single_domain"] = domains <= 2
    stats["count_single_domain"] = int(domains <= 2)
    stats["count_multi_domain"] = int(domains > 2)


def reconcile_heading_types(table):
    """Recheck year evidence after projecting headings onto an annotated body."""
    affected = []
    for c, heading in enumerate(table["header"][-1]):
        if not (table["col_types"][c] or table["col_type_perfect"][c]):
            continue
        text, links, items, types = (
            [row[c] for row in body(table, field)] for field in ("text", "link", "entity", "types")
        )
        if any(types) and not any(year_type_evidence(heading, text, links, items, types)):
            affected.append(c)
    _retire_types(table, affected)
    return affected


def reconcile_identities(table, index):
    """Retire votes derived from superseded direct links, retaining independent evidence."""
    edits = apply_identity_guards(table, index)
    if not edits:
        return []
    stats = table["stats"]
    h = len(table["header"])
    affected = set()
    for r, c, old, new in edits:
        if not table["link"][h+r][c]:
            # Reviewed matches are inferred but no longer automatic transfers.
            stats["column_repeats"] -= 1
            stats["entities_inferred"] -= int(not new)
            continue
        affected.add(c)
        before = index.types(old)
        after = table["types"][h+r][c]
        if not new:
            stats["entities_found"] -= 1
            stats["entities_not_found"] += 1
        delta = int(bool(after)) - int(bool(before))
        stats["types_found"] += delta
        stats["types_not_found"] -= delta
        if tuple(before) != tuple(after):
            common = index.common_types()
            for group, direction in ((before, -1), (after, 1)):
                for kind in group:
                    key = "generic_types" if kind in common else "specific_types"
                    stats[key] += direction
                    if stats[key]:
                        table["tags"][key] = True
                    else:
                        table["tags"].pop(key, None)
    if stats.get("column_repeats") == 0:
        del stats["column_repeats"]
    # A reviewed assignment is not an independent vote for a column type.
    _retire_types(table, affected)
    if any(v < 0 for v in stats.values() if isinstance(v, int)):
        raise ValueError("Inconsistent annotation counts")
    return edits
