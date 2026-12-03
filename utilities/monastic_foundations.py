"""Recognize contextual links in the Foundation column of monastic-house lists."""

import re

from utilities.wikidata_index import name_key


FOUNDATION_NAME = re.compile(
    r"\b(?:abbey|priory|monastery|nunnery|friary|(?:black|grey|gray|white)friars|grange|preceptory|charterhouse)\b",
)
LOCALITY_TYPES = {"Q515", "Q532", "Q3957", "Q1115575"}  # city, village, town, civil parish
MONASTIC_TYPES = {"Q44613", "Q2750108", "Q160742", "Q1701174", "Q20672229"}
CASTLE = "Q23413"
GATEHOUSE = "Q277760"


def monastic_foundation_conflicts(source_title, header, text, item, *, label, types):
    """Check whether an authored link names a locality or surviving component instead of the foundation."""
    if not name_key(source_title).startswith("list of monastic houses in ") or name_key(header) != "foundation":
        return False
    visible = name_key(text)
    if not FOUNDATION_NAME.search(visible):
        return False

    target = name_key(label(item))
    if not target:
        return False
    target_types = set(types(item))
    if MONASTIC_TYPES.intersection(target_types):
        return False
    if GATEHOUSE in target_types and target.endswith(" gatehouse") and "gatehouse" not in visible:
        return True
    if FOUNDATION_NAME.search(target):
        return False
    if LOCALITY_TYPES.intersection(target_types):
        return True
    if CASTLE in target_types and target.endswith(" castle") and "castle" not in visible:
        return True
    return target.endswith(" holy well") and "holy well" not in visible
