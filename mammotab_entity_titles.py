"""Write the title dictionary used by the legacy title collection workflow."""

import argparse
from pathlib import Path
import pickle

from utilities.utils import normalize_links
from utilities.wikimedia_snapshots import wikipedia_pages


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dump", type=Path)
    args = parser.parse_args()
    titles = {normalize_links(page.title): page.id for page in wikipedia_pages(args.dump) if page.title}
    destination = Path("wiki_entities_titles") / args.dump.name
    destination.mkdir(parents=True, exist_ok=True)
    with (destination / "diz.pickle").open("wb") as stream:
        pickle.dump(titles, stream)


if __name__ == "__main__":
    main()
