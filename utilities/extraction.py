"""Extract MammoTab tables from an individual Wikipedia article."""

from dataclasses import dataclass
import re

import wikitextparser as wtp

from utilities.decorative_file_links import decorated_article_link, decoration_columns, may_have_decorative_file
from utilities.inline_swatch_rows import reparse_inline_swatch_rows
from utilities.markup_recovery import (align_missing_spans, has_residual_markup, recovered_text,
                                       reparse_truncated_table, split_reference_column)
from utilities.section_headers import recover_sections
from utilities.tables import body, link_counts, rebuild_cells
from utilities.tokenizer import Tokenizer
from utilities.utils import clean_cell
from utilities.visible_cell_qualifiers import (ABBREVIATION_TEMPLATES, abbreviation_text, biographical_link,
                                               has_abbreviation_template, has_birth_death_header_markup,
                                               is_birth_death_header)
from utilities.wikitext_cell_values import recover_cell_value


NOTE_TEMPLATES = {"efn", "efn-la", "efn-lr", "efn-ua", "efn-ur", "sfn", "sfnp"}
INLINE_TEMPLATES = {"nowrap": "1", "nobreak": "1", "small": "1", "sort": "2"}
FLAG_TEMPLATES = {"flag", "flagcountry", "flag country"}
FLAG_ICON_TEMPLATES = {"flagicon", "flag icon"}
GEOGRAPHIC_HEADERS = {"country", "headquarters", "nationality"}
LOCALITY_HEADERS = {"city", "location", "municipality", "town"}
NAME_MARKUP = re.compile(r"[\[\]{}<>|]")


@dataclass(frozen=True)
class ExtractionOptions:
    max_rows: int = 10000
    max_columns: int = 1000
    max_headers: int = 200
    external_context: bool = False
    min_links: int = 3


def _hidden_span(tag):
    display = []
    for declaration in tag.attrs.get("style", "").casefold().split(";"):
        property_name, _, value = declaration.partition(":")
        if property_name.strip() == "display":
            display.append("".join(value.split()))
    return bool(display) and all(value in {"none", "none!important"} for value in display)


def _template_name(template):
    return " ".join(template.name.casefold().replace("_", " ").split()).removeprefix("template:").strip()


def _template_argument(template, *names):
    for name in names:
        argument = template.get_arg(name)
        if argument is not None:
            return argument.value.strip()
    return None


def _sortname_markup(template):
    first = _template_argument(template, "1", "first")
    last = _template_argument(template, "2", "last")
    if first is None or last is None or template.get_arg("demo") is not None:
        return None
    name = " ".join(part for part in (first, last) if part)
    if not name or NAME_MARKUP.search(name):
        return None
    if _template_argument(template, "nolink") or name == "-":
        return name
    target = _template_argument(template, "3", "link")
    if not target:
        disambiguator = _template_argument(template, "dab")
        target = f"{name} ({disambiguator})" if disambiguator else name
    if NAME_MARKUP.search(target):
        return None
    return f"[[{target}|{name}]]"


def _flag_markup(template, name, country_lookup):
    country = _template_argument(template, "1")
    if not country or NAME_MARKUP.search(country):
        return None
    # Flag country variants can point to military or historical entities. The
    # basic Country data alias does not identify those variant-specific targets.
    if name != "flag" and _template_argument(template, "variant", "2"):
        return None
    match = country_lookup(country)
    if not match:
        return None
    target, shortname = match
    explicit = _template_argument(template, "name")
    label = (country if explicit is None else explicit) if name == "flag" else explicit or shortname
    return f"[[{target}|{label}]]" if label and not NAME_MARKUP.search(label) else None


def _flag_icon_markup(template, raw, country_lookup):
    start, end = template.span
    country = _template_argument(template, "1")
    label = " ".join(raw[end:].split())
    if (raw[:start].strip() or len(template.arguments) != 1 or not country or not label
            or NAME_MARKUP.search(country) or NAME_MARKUP.search(label)):
        return None
    match = country_lookup(country)
    if not match:
        return None
    target, shortname = match
    if NAME_MARKUP.search(target) or label not in {" ".join(value.split()) for value in (target, shortname)}:
        return None
    return f"[[{target}|{label}]]"


def _parse_cell(raw, country_lookup=None, *, geographic=False, heading_abbreviations=False, recovered=False):
    cell = wtp.parse(raw)
    folded = raw.lower()
    replacements = []
    if "<ref" in folded:
        replacements.extend((*tag.span, "") for tag in cell.get_tags("ref"))
    if "<span" in folded and "display" in folded:
        replacements.extend((*tag.span, "") for tag in cell.get_tags("span") if _hidden_span(tag))
    if "{{" in raw:
        for template in cell.templates:
            name = _template_name(template)
            if name in NOTE_TEMPLATES:
                replacements.append((*template.span, ""))
            elif heading_abbreviations and name in ABBREVIATION_TEMPLATES:
                visible = abbreviation_text(template)
                if visible is not None:
                    replacements.append((*template.span, visible))
            elif recovered and (visible := recovered_text(template, name)) is not None:
                replacements.append((*template.span, visible))
            elif name == "sortname":
                visible = _sortname_markup(template)
                if visible is not None:
                    replacements.append((*template.span, visible))
            elif name in FLAG_TEMPLATES and country_lookup is not None and template.string == raw.strip():
                visible = _flag_markup(template, name, country_lookup)
                if visible is not None:
                    replacements.append((*template.span, visible))
            elif name in FLAG_ICON_TEMPLATES and geographic and country_lookup is not None:
                # The icon can qualify a person, team or federation. Geographic
                # columns with a matching plain country name identify the place.
                visible = _flag_icon_markup(template, raw, country_lookup)
                if visible is not None:
                    replacements.append((0, len(raw), visible))
            elif name in INLINE_TEMPLATES and (name != "small" or template.string == raw.strip()):
                argument = template.get_arg(INLINE_TEMPLATES[name])
                if argument is not None:
                    replacements.append((*template.span, argument.value))
    if not replacements:
        return cell
    # Apply outer replacements first and clean only the visible inline arguments.
    parts = []
    position = 0
    for start, end, visible in sorted(replacements, key=lambda replacement: (replacement[0], -replacement[1])):
        if start >= position:
            parts.append(raw[position:start])
            if visible:
                parts.append(_parse_cell(visible, country_lookup, heading_abbreviations=heading_abbreviations).string)
        position = max(position, end)
    parts.append(raw[position:])
    return wtp.parse("".join(parts))


def _visible_label(markup):
    return " ".join(markup.plain_text().replace("†", "").split())


def _has_locality_qualifier(cell, links):
    if len(links) != 2 or len(cell.templates) != 1:
        return False
    template, = cell.templates
    if _template_name(template) != "small" or len(template.arguments) != 1:
        return False
    argument = template.get_arg("1")
    if argument is None:
        return False
    payload = argument.value.strip()
    start, end = template.span
    return (payload.startswith("(") and payload.endswith(")") and payload[1:-1].strip() == links[1].string
            and cell.string[:start].strip() == links[0].string and not cell.string[end:].strip())


def _cell_link(cell, locality, decorative=False):
    links = cell.wikilinks
    if not links:
        return ""
    link = links[0]
    if len(links) != 1 and not (locality and _has_locality_qualifier(cell, links)):
        link = decorated_article_link(links) if decorative else None
        if link is None:
            return ""
    if "{{" in cell.string and any(tag.span[0] <= link.span[0] < tag.span[1]
                                   for tag in (*cell.templates, *cell.parser_functions)):
        return ""
    label = _visible_label(link)
    if label and label == _visible_label(cell):
        return link.target.strip().replace(" ", "_")
    return ""


def _extract_cells(source, wiki, options, tokenizer, country_lookup, abbreviations, birth_death, restored=()):
    values = source.data()
    if not values or len(values) > options.max_rows:
        return None
    width = max(map(len, values))
    if not width or width > options.max_columns:
        return None
    headers = 0
    source_cells = source.cells()
    if wiki == "enwiki" and source_cells:
        split_reference_column(source, values, source_cells)
        if "span" in source.string.lower():
            align_missing_spans(values, source_cells)
        width = max(map(len, values))
        if width > options.max_columns:
            return None
    for row in source_cells:
        cells = [cell for cell in row if cell is not None]
        if not cells or any(not cell.is_header or cell.attrs.get("scope", "").lower() in {"row", "rowgroup"}
                            for cell in cells):
            break
        headers += 1
    if headers > options.max_headers or headers >= len(values):
        return None

    table = {"caption": clean_cell(source.caption or ""), "text": [], "link": [], "cell_types": []}
    geographic_columns = set()
    locality_columns = set()
    decorative_columns = set()
    biographical_columns = set()
    for row_index, row in enumerate(values):
        text_row, link_row, types_row = [], [], []
        for column, value in enumerate(row + [""] * (width - len(row))):
            raw = str(value or "")
            if wiki == "enwiki" and "]]" in raw and row_index < len(source_cells) and not raw.lstrip().startswith("[["):
                authored = source_cells[row_index]
                if column < len(authored):
                    raw = recover_cell_value(raw, authored[column])
            decorative = column in decorative_columns and may_have_decorative_file(raw)
            heading_abbreviations = abbreviations and row_index < headers and has_abbreviation_template(raw)
            recovered = False
            if restored and row_index < len(source_cells) and column < len(source_cells[row_index]):
                authored_cell = source_cells[row_index][column]
                recovered = authored_cell is not None and authored_cell.span[0] in restored
            cell = _parse_cell(raw.replace("\n", " "), country_lookup, geographic=column in geographic_columns,
                               heading_abbreviations=heading_abbreviations, recovered=recovered)
            text_row.append(clean_cell(cell.string))
            link = _cell_link(cell, column in locality_columns, decorative)
            if not link and column in biographical_columns:
                link = biographical_link(cell)
            link_row.append(link)
            types_row.append(tokenizer.GetType(cell.string))
        if row_index == headers - 1:
            roles = {column: title.casefold() for column, title in enumerate(text_row)}
            if country_lookup is not None:
                geographic_columns = {column for column, role in roles.items() if role in GEOGRAPHIC_HEADERS}
            if wiki == "enwiki":
                locality_columns = {column for column, role in roles.items() if role in LOCALITY_HEADERS}
                decorative_columns = decoration_columns(text_row)
            if birth_death:
                biographical_columns = {column for column, title in enumerate(text_row) if is_birth_death_header(title)}
        table["text"].append(text_row)
        table["link"].append(link_row)
        table["cell_types"].append(types_row)
    table["header"] = table["text"][:headers]
    return table


def extract_tables(page, wiki, options, *, country_lookup=None):
    if page.namespace != "0" or page.redirect or "{|" not in page.text:
        return
    parsed = wtp.parse(page.text)
    tokenizer = Tokenizer()
    linking_templates = {"sortname"}
    if country_lookup is not None:
        linking_templates |= FLAG_TEMPLATES | FLAG_ICON_TEMPLATES
    abbreviations = wiki == "enwiki" and has_abbreviation_template(page.text)
    birth_death = wiki == "enwiki" and has_birth_death_header_markup(page.text)
    swatch_markup = wiki == "enwiki" and 'style="background:{{party color|' in page.text
    for ordinal, source in enumerate(parsed.tables, 1):
        classes = source.attrs.get("class", "").split()
        if "wikitable" not in classes:
            continue
        if not source.wikilinks and not any(_template_name(template) in linking_templates for template in source.templates):
            continue
        if swatch_markup and (isolated := reparse_inline_swatch_rows(source)) is not None:
            source = isolated
        table = _extract_cells(source, wiki, options, tokenizer, country_lookup, abbreviations, birth_death)
        if table is None:
            continue
        if wiki == "enwiki" and any(has_residual_markup(value) for row in table["text"] for value in row):
            if repair := reparse_truncated_table(source):
                isolated, restored = repair
                corrected = _extract_cells(isolated, wiki, options, tokenizer, country_lookup, abbreviations,
                                           birth_death, restored)
                if corrected is not None:
                    table = corrected
        if wiki == "enwiki" and table["header"]:
            table = recover_sections(source, table)
        counts = link_counts(body(table, "link"))
        maximum = max(counts, default=0)
        if maximum < options.min_links:
            continue
        table["target_col"] = [column for column, count in enumerate(counts) if count == maximum]
        rebuild_cells(table)
        if options.external_context:
            table["external_context"] = {
                (section.title or ""): section.contents for section in parsed.sections
            }
        yield f"{wiki}-{page.id}-{ordinal}", table
