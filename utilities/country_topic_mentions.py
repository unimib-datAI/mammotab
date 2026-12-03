"""Ground country labels whose source links point to national energy articles."""

from utilities.wikimedia_snapshots import split_link


COUNTRY_TOPIC_STATUS = "country_topic"
ENERGY_TOPIC_PREFIXES = ("Wind power in ", "Renewable energy in ", "Electricity sector in ", "Energy in ")


def _country_suffix(title):
    return next((title.removeprefix(prefix) for prefix in ENERGY_TOPIC_PREFIXES if title.startswith(prefix)), "")


def _suffix_matches(suffix, country, canonical_country):
    forms = (suffix, suffix[4:]) if suffix.casefold().startswith("the ") else (suffix,)
    return {item for form in forms if (item := canonical_country(form))} == {country}


def country_topic_item(header, text, link, item, *, resolve_topic, canonical_country, countries, is_country):
    """Return a country only when the text, article title and sole P17 agree."""
    if header.strip().casefold() != "country":
        return ""
    topic, fragment = split_link(link)
    suffix = _country_suffix(topic)
    if fragment or not suffix:
        return ""
    claims = countries(item)
    if len(claims) != 1 or claims[0] == item:
        return ""
    country = claims[0]
    if canonical_country(text) != country or not is_country(country):
        return ""
    if not _suffix_matches(suffix, country, canonical_country):
        return ""
    terminal, exists = resolve_topic(topic)
    if not exists or (terminal != topic and not _suffix_matches(_country_suffix(terminal), country, canonical_country)):
        return ""
    return country
