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
    def test_cta_does_not_count_a_repeated_entity_as_distinct_evidence(self):
        from utilities.wikidata_annotations import TableAnnotator

        class Index:
            def has_item(self, item):
                return item in {"Q11", "Q12", "Q13", "Q20"}

            @staticmethod
            def common_types():
                return set()

            @staticmethod
            def types(item):
                return {"Q1": ("Q11",), "Q2": ("Q12",), "Q3": ("Q13",)}[item]

            @staticmethod
            def parents(item):
                return ("Q20",) if item in {"Q11", "Q12", "Q13"} else ()

        index = Index()
        annotator = TableAnnotator(index, "enwiki")
        items = ("Q1",) * 5 + ("Q2", "Q3")
        types = tuple(map(index.types, items))
        coverage, best = annotator._column_types(types, items=items)
        self.assertAlmostEqual(dict(coverage)["Q11"], 5 / 7)
        self.assertEqual(best, "Q20")

    def test_cta_prefers_broader_class_if_the_specialization_covers_fewer_cells(self):
        from utilities.wikidata_annotations import TableAnnotator

        class Index:
            def has_item(self, item):
                return item in {"Q10", "Q11"}

            def common_types(self):
                return set()

            def types(self, item):
                return ()

            def parents(self, item):
                return ("Q10",) if item == "Q11" else ()

        annotator = TableAnnotator(Index(), "enwiki")
        _, best = annotator._column_types([("Q11",)] * 5 + [("Q10",)])
        self.assertEqual(best, "Q10")
        _, best = annotator._column_types([("Q11",)] * 6)
        self.assertEqual(best, "Q11")

    def test_cta_does_not_assign_a_distant_common_ancestor(self):
        from utilities.wikidata_annotations import TableAnnotator

        class Index:
            def has_item(self, item):
                return item in {"Q1", "Q2", "Q11", "Q12", "Q13", "Q21", "Q22", "Q23", "Q100"}

            def common_types(self):
                return set()

            def types(self, item):
                return ()

            def parents(self, item):
                fixed = {"Q1": "Q11", "Q2": "Q21", "Q11": "Q12", "Q21": "Q22",
                         "Q12": "Q13", "Q22": "Q23", "Q13": "Q100", "Q23": "Q100"}
                return (fixed[item],) if item in fixed else ()

        annotator = TableAnnotator(Index(), "enwiki")
        _, best = annotator._column_types([("Q1",), ("Q2",), ("Q2",)])
        self.assertEqual(best, "")

    def test_cta_refines_a_type_only_when_its_supporting_cells_are_preserved(self):
        from utilities.wikidata_annotations import TableAnnotator

        class Index:
            def has_item(self, item):
                return item in {"Q10", "Q20", "Q21", "Q30", "Q31", "Q33", "Q34"}

            def common_types(self):
                return set()

            def types(self, item):
                return ()

            def parents(self, item):
                return {"Q20": ("Q10",), "Q21": ("Q10",), "Q30": ("Q20",),
                        "Q31": ("Q20", "Q21"), "Q33": ("Q20", "Q21"),
                        "Q34": ("Q20", "Q21")}.get(item, ())

        annotator = TableAnnotator(Index(), "enwiki")
        self.assertEqual(annotator._column_types([("Q30", "Q10"), ("Q30",), ("Q31",)])[1], "Q20")
        self.assertEqual(annotator._column_types([("Q30", "Q10"), ("Q30",), ("Q10",)])[1], "Q10")
        self.assertEqual(annotator._column_types([("Q31", "Q10"), ("Q33",), ("Q34",)])[1], "Q10")

    def test_cta_excludes_placeholders_only_with_named_distinct_entities(self):
        from utilities.wikidata_annotations import TableAnnotator

        class Index:
            def has_item(self, item):
                return item == "Q5"

            def common_types(self):
                return set()

            def types(self, item):
                return ()

            def parents(self, item):
                return ()

            def label_candidates(self, language, cell):
                return {"Alice": ("Q1",), "Bob": ("Q2",), "Carol": ("Q3",)}.get(cell, ())

        annotator = TableAnnotator(Index(), "enwiki")
        items = ("Q1", "Q2", "Q3", "", "", "")
        types = (("Q5",),) * 3 + ((),) * 3
        self.assertEqual(annotator._select_column_type(("Alice", "Bob", "Carol", "", "—", "N/A"), items, types)[1], "Q5")
        self.assertEqual(annotator._select_column_type(("1", "2", "3", "", "—", "N/A"), items, types)[1], "")

    def test_cpa_requires_an_unambiguous_majority_of_distinct_pairs(self):
        from utilities.wikidata_annotations import PredicateAnnotator

        class Index:
            def predicates(self, subject, target):
                return {
                    ("Q1", "Q10"): ("P17", "P131"),
                    ("Q2", "Q20"): ("P17", "P131"),
                    ("Q3", "Q30"): ("P17",),
                }.get((subject, target), ())

        annotator = PredicateAnnotator(Index())
        self.assertEqual(annotator.annotate([("Q1", "Q10")] * 5), {})
        self.assertEqual(annotator.annotate([("Q1", "Q10"), ("Q2", "Q20")]), {})
        self.assertEqual(annotator.annotate([("Q1", "Q10"), ("Q3", "Q30"), ("Q4", "Q40")]), {(0, 1): "P17"})
        self.assertEqual(annotator.annotate([("Q3", "Q30"), ("Q4", "Q40")]), {})

    def test_cpa_emits_ordered_subject_and_object_columns(self):
        from utilities.wikidata_annotations import PredicateAnnotator

        class Index:
            def predicates(self, subject, target):
                return {
                    ("Q1", "Q10"): ("P155",), ("Q2", "Q20"): ("P155",),
                    ("Q10", "Q1"): ("P156",), ("Q20", "Q2"): ("P156",),
                }.get((subject, target), ())

        pairs = [("Q10", "Q1"), ("Q20", "Q2"), ("Q30", "Q3")]
        self.assertEqual(PredicateAnnotator(Index()).annotate(pairs), {(0, 1): "P156", (1, 0): "P155"})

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
