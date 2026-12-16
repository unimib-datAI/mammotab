import unittest
from copy import deepcopy

from utilities.tables import body, filter_table, filter_with_repair


def source_table(header, rows):
    text = [header] + [values for values, _ in rows]
    return {
        "header": [header],
        "text": text,
        "link": [[""] * len(header)] + [links for _, links in rows],
        "cell_types": [["STRING"] * len(header) for _ in text],
    }


def terms(count):
    header = ["№" if count == 6 else "", "Name", "Term of office", "Term of office", "Political party", "Legislature"]
    return source_table(header, [
        ([str(i), f"Name {i}", str(1970 + i), str(1971 + i), "DC", f"Term {i}"],
         ["", f"Name_{i}" if i < 3 else "", "", "", "Christian_Democracy_(Italy)", ""])
        for i in range(count)
    ])


def mergers():
    header = ["New rural   municipality", "Merging rural   municipality(s)",
              "Merging town(s)", "Merging village(s)"] + ["Other"] * 5
    rows = [([f"New {i}", f"Old {i}"] + [""] * 7, [f"New_{i}", f"Old_{i}"] + [""] * 7)
            for i in range(47)]
    for i, name, place, column in [(14, "Grey", "St. Claude", 3), (24, "Mossey River", "Winnipegosis", 3),
                                    (38, "Sifton", "Oak Lake", 2)]:
        values = [name, name] + [""] * 7
        links = ["Rural_Municipality_of_" + name.replace(" ", "_")] * 2 + [""] * 7
        values[column] = place
        links[column] = place.replace(" ", "_") + ",_Manitoba"
        rows[i] = values, links
    return source_table(header, rows)


class RegressionFilterTests(unittest.TestCase):
    def test_constant_linked_affiliation_is_preserved_only_when_requested(self):
        for name, count in (("enwiki-17810191-1", 6), ("enwiki-17814648-1", 12)):
            with self.subTest(name=name):
                source = terms(count)
                original = deepcopy(source)
                self.assertEqual(len(filter_table(source, "en")["header"][0]), 5)
                result = filter_with_repair(name, source, "en")
                for field in ("header", "text", "link", "cell_types"):
                    self.assertEqual(result[field], source[field])
                self.assertEqual(result["target_col"], [4])
                self.assertEqual(result["col_by_row"]["4"], ["DC"] * count)
                self.assertEqual(result["cells"][1][8:10], ["DC", "Christian_Democracy_(Italy)"])
                self.assertIsNone(filter_with_repair(name, source, "en", min_links=count + 1))
                self.assertEqual(source, original)

    def test_party_repair_requires_matching_snapshot_structure_and_links(self):
        for field, row, value in (("text", 0, "Party"), ("text", 1, "Other"),
                                  ("link", 1, ""), ("link", 2, "Unrelated"), ("link", 3, "Party#DC")):
            with self.subTest(field=field, row=row):
                table = terms(6)
                table[field][row][4] = value
                self.assertEqual(filter_with_repair("enwiki-17810191-1", table, "en"), filter_table(table, "en"))
        for name, language in (("enwiki-17810191-2", "en"), ("enwiki-17814648-1", "en"),
                               ("enwiki-17810191-1", "it")):
            table = terms(6)
            self.assertEqual(filter_with_repair(name, table, language), filter_table(table, language))

    def test_mergers_use_the_town_or_village_before_sparse_columns_are_removed(self):
        table = mergers()
        original = deepcopy(table)
        self.assertEqual(len(body(filter_table(table, "en"), "text")), 44)
        result = filter_with_repair("enwiki-44160701-1", table, "en")
        for field in ("header", "text", "link", "cell_types"):
            self.assertEqual(result[field], [row[:2] for row in table[field]])
        self.assertEqual(len(result["col_by_row"]["0"]), 47)
        self.assertEqual(result["target_col"], [0, 1])
        self.assertEqual(table, original)

    def test_mergers_need_independent_place_links_for_each_repeated_row(self):
        table = mergers()
        table["link"][15][3] = ""
        table["link"][25][3] = "Other,_Manitoba"
        table["link"][39][0] = table["link"][39][1] = "Sifton_(disambiguation)"
        self.assertEqual(filter_with_repair("enwiki-44160701-1", table, "en"), filter_table(table, "en"))
        table = mergers()
        self.assertEqual(filter_with_repair("enwiki-44160701-2", table, "en"), filter_table(table, "en"))
        table["header"][0][1] = "Other"
        self.assertEqual(filter_with_repair("enwiki-44160701-1", table, "en"), filter_table(table, "en"))
