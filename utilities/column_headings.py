"""Recover roles lost in projection. Require the reviewed source and grid shape."""

import re
from utilities.tables import rebuild_cells


def align_projected_headings(table):
    source = table.get("source", {})
    if source.get("wiki") != "enwiki" or not table.get("header"):
        return False
    page = str(source.get("page_id", ""))
    h = len(table["header"])
    header = table["header"][-1]
    if page == "4266196" and header == [
        "Player", "Hometown", "Origin", "Drafted by", "Drafted from", "Year", "Round", "Overall", ""
    ]:
        # The blank initial heading in !!!Player was read as trailing.
        new = [""] + header[:-1]
        for field in ("link", "cell_types"):
            cells = table[field][h-1]
            table[field][h-1] = cells[-1:] + cells[:-1]
    elif (page == "36891779" and table["header"] == [["Points"] * 6, [""] * 6]):
        new = ["Player", "Team", "Played", "Goals", "Assists", "Points"]
    elif page == "62620209" and header == ["Year", "Nationality", "Recipient"]:
        # The HTML td inside a wiki row joins year and nationality.
        rows = table["text"][h:]
        split = {str(i): list(header) for i, row in enumerate(rows) if re.fullmatch(r"\d{4}", row[0])}
        if not any(re.match(r"^\d{4}\s+\S", row[0]) for row in rows):
            return False
        if split:
            table["row_header_overrides"] = split
        new = ["Year / Nationality", "Recipient", "Position"]
    elif page in {"57920068", "62258232", "65783887"} and header == ["Rank", "Player"]:
        rows = table["text"][h:]
        overrides = {str(i): list(header) for i, row in enumerate(rows) if re.fullmatch(r"\d+=?", row[0])}
        if not any(row[0].endswith("=") for row in rows) or not overrides or len(overrides) >= len(rows):
            return False
        table["row_header_overrides"] = overrides
        new = ["Player", "Club"]
    else:
        return False
    table["header"][-1] = table["text"][h-1] = new
    if "cells" in table:
        rebuild_cells(table)
    return True
