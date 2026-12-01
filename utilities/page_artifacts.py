"""Read and write the page artifacts shared by the standalone stage commands."""

import gzip
import json
import os
from pathlib import Path
import tempfile

from utilities.tables import rebuild_cells
from utilities.tokenizer import Tokenizer


def pages_in(directory, recursive=False):
    directory = Path(directory)
    if not directory.is_dir():
        raise FileNotFoundError(f"Page directory does not exist: {directory}")
    paths = directory.rglob("diz_*.json.gz") if recursive else directory.glob("diz_*.json.gz")
    for path in sorted(paths):
        with gzip.open(path, "rt", encoding="utf-8") as source:
            yield path, json.load(source)


def write_page(directory, filename, page):
    directory = Path(directory)
    directory.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as handle:
        temporary = Path(handle.name)
    try:
        with gzip.open(temporary, "wt", encoding="utf-8") as target:
            json.dump(page, target, ensure_ascii=False)
        os.replace(temporary, directory / filename)
    finally:
        temporary.unlink(missing_ok=True)


def normalize_page_table(table):
    """Rebuild derived fields when reading page artifacts made by earlier versions."""
    header = table.get("header") or []
    table["header"] = header
    tokens = table.get("cell_types", [])
    text = table["text"]
    if len(tokens) != len(text) or any(len(types) != len(row) for types, row in zip(tokens, text)):
        tokenizer = Tokenizer()
        table["cell_types"] = [[tokenizer.GetType(value) for value in row] for row in text]
    rebuild_cells(table)
    return table
