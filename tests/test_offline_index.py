import bz2
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]


def statement(target, rank="normal"):
    return {
        "rank": rank,
        "mainsnak": {"snaktype": "value", "datavalue": {"value": {"id": target}}},
    }


def item(qid, titles=None, claims=None, aliases=None, labels=None, descriptions=None):
    return {
        "id": qid,
        "type": "item",
        "sitelinks": {
            wiki: {"site": wiki, "title": title}
            for wiki, title in (titles or {}).items()
        },
        "claims": claims or {},
        "aliases": {
            lang: [{"language": lang, "value": name} for name in names]
            for lang, names in (aliases or {}).items()
        },
        "labels": {
            lang: {"language": lang, "value": name}
            for lang, name in (labels or {}).items()
        },
        "descriptions": {
            lang: {"language": lang, "value": description}
            for lang, description in (descriptions or {}).items()
        },
    }


def write_snapshot(path, entities):
    with bz2.open(path, "wt", encoding="utf-8") as target:
        target.write("[\n")
        target.write(",\n".join(json.dumps(entity, ensure_ascii=False) for entity in entities))
        target.write("\n]\n")


def script(name, *args, cwd=ROOT):
    offline_runner = """
import runpy
import sys
from pathlib import Path

def refuse_network(event, _):
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto", "socket.gethostbyname"}:
        raise RuntimeError(f"Network access during offline test: {event}")

sys.addaudithook(refuse_network)
sys.argv = sys.argv[1:]
sys.path.insert(0, str(Path(sys.argv[0]).parent))
runpy.run_path(sys.argv[0], run_name="__main__")
"""
    return subprocess.run(
        [sys.executable, "-c", offline_runner, str(ROOT / name), *map(str, args)],
        capture_output=True, text=True, timeout=30, cwd=cwd,
    )


def cli(*args):
    return script("mammotab.py", *args)


class OfflineIndexTests(unittest.TestCase):
    def test_build_snapshot_and_find_wikidata_facts(self):
        with tempfile.TemporaryDirectory() as temporary:
            snapshot = Path(temporary) / "wikidata.json.bz2"
            index_path = Path(temporary) / "wikidata.sqlite"
            write_snapshot(snapshot, [
                item("Q1", {"enwiki": "Città Alta", "itwiki": "Città alta"},
                     {"P31": [statement("Q9"), statement("Q3", "preferred")],
                      "P17": [statement("Q2"), statement("Q9", "deprecated")]},
                     {"it": ["Borgo alto"]}, {"it": "Città alta"}, {"it": "centro storico"}),
                item("Q2"), item("Q3", claims={"P279": [statement("Q4")]}),
                item("Q4"),
            ])
            result = cli("index", snapshot, index_path, "--wiki", "enwiki", "--wiki", "itwiki")
            self.assertEqual(result.returncode, 0, result.stderr)

            from utilities.wikidata_index import WikidataIndex

            with WikidataIndex(index_path) as index:
                self.assertEqual(index.title("enwiki", "Citt%C3%A0_Alta#Storia"), ("Q1",))
                self.assertEqual(index.title("itwiki", "Città alta"), ("Q1",))
                self.assertEqual(index.types("Q1"), ("Q3",))
                self.assertEqual(index.parents("Q3"), ("Q4",))
                self.assertEqual(index.aliases("Q1", "it"), ("Borgo alto",))
                self.assertEqual(index.label_candidates("it", "borgo alto"), ("Q1",))
                self.assertEqual(index.describe("Q1", "it"), ("Città alta", "centro storico"))
                self.assertEqual(index.predicates("Q1", "Q2"), ("P17",))
                self.assertEqual(index.predicates("Q1", "Q9"), ())
                self.assertFalse(index.has_item("Q9"))

    def test_incomplete_dump_never_publishes_an_index(self):
        with tempfile.TemporaryDirectory() as temporary:
            snapshot = Path(temporary) / "incomplete.json"
            index = Path(temporary) / "wikidata.sqlite"
            snapshot.write_text("[\n" + json.dumps(item("Q1")) + ",\n", encoding="utf-8")
            result = cli("index", snapshot, index)
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("incomplete Wikidata snapshot", result.stderr)
            self.assertFalse(index.exists())


if __name__ == "__main__":
    unittest.main()
