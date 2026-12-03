"""Resolve industry mentions when a link names the underlying field or resource."""

from utilities.tables import body
from utilities.wikidata_index import entity_number, name_key


INDUSTRY_STATUS = "row_p452"
COMPANY_HEADERS = {"company", "companies", "company name", "name of company", "corporation"}
BUSINESS_MEASURES = {"revenue", "revenues", "sales"}
TYPE_OF_INDUSTRY = "Q136653105"
NON_INDUSTRY_TYPES = {
    "Q2465832", "Q11862829",  # branch of science, academic discipline
    "Q131700004", "Q140478661",  # type of natural resource, type of fuel
}


def _column_roles(header):
    columns = [tuple(name_key(value) for value in column if value.strip()) for column in zip(*header)]
    roles = [column[-1] if column else "" for column in columns]
    industries = [column for column, role in enumerate(roles) if role == "industry"]
    companies = [column for column, role in enumerate(roles) if role in COMPANY_HEADERS]
    if not companies and any(name.split(maxsplit=1)[0] in BUSINESS_MEASURES
                             for column in columns for name in column):
        companies = [column for column, role in enumerate(roles) if role == "name"]
    return companies, industries


def industry_mentions(table, entity_rows, status_rows, *, direct_evidence, industries, types, names):
    """Yield body (row, column, item) with independent link, label and industry evidence."""
    companies, targets = _column_roles(table.get("header", ()))
    if len(companies) != 1 or len(targets) != 1:
        return
    company_col, = companies
    target_col, = targets
    rows = zip(body(table, "text"), body(table, "link"), entity_rows, status_rows)
    for row, (text, links, entities, statuses) in enumerate(rows):
        if not all(links[col] and statuses[col] in direct_evidence and entity_number(entities[col]) is not None
                   for col in (company_col, target_col)):
            continue
        company, original = entities[company_col], entities[target_col]
        observed_types = set(types(original))
        if not observed_types or not observed_types <= NON_INDUSTRY_TYPES:
            continue
        mention = name_key(text[target_col])
        if not mention:
            continue
        titles = {f"{mention} {suffix}" for suffix in ("industry", "(industry)", "sector", "(sector)")}
        candidates = {item for item in industries(company) if TYPE_OF_INDUSTRY in types(item)
                      and any(name_key(label) in titles for label in names(item))}
        if len(candidates) == 1:
            candidate, = candidates
            yield row, target_col, candidate
