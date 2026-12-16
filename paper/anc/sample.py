"""Draw the CEA sample for independent human review on the final archive.

The selection digest identifies the coordinates. The three file digests
also cover the corrected headings, assigned items and sampling weights.
Keep the key away from both reviewers.
"""
import argparse
from collections import Counter, defaultdict
from hashlib import sha256
from itertools import groupby
import json
from pathlib import Path
import re
import unicodedata
from zipfile import ZipFile

HERE = Path(__file__).resolve().parent
SEED = "MammoTab-2026-v3-alpha-sample-01"
PER_STRATUM = 50
DIRECT = {"title", "redirect", "redirect_title"}


def rank(*tokens):
    msg = json.dumps([SEED, *tokens], ensure_ascii=True, separators=(",", ":"))
    return sha256(msg.encode("ascii")).hexdigest()


def label(text):
    return unicodedata.normalize("NFC", " ".join(text.split()))


def page_cells(tables):
    direct = defaultdict(set)
    targets = []
    for name, t in tables.items():
        h = len(t["header"])
        for j in range(len(t["text"][h])):
            heading = label(t["header"][-1][j]) if h else ""
            names = [label(row[j]) for row in t["text"]]
            runs = Counter()
            for value, rows in groupby(range(h, len(names)), key=names.__getitem__):
                if any(t["link"][i][j] for i in rows):
                    runs[value] += 1
            for i in range(h, len(names)):
                state, q = t["link_status"][i][j], t["entity"][i][j]
                key = names[i], heading
                if heading and state in DIRECT and t["link"][i][j] and re.fullmatch(r"Q[0-9]+", q):
                    direct[key].add(name)
                if state == "column_repeat":
                    if not runs[names[i]]:
                        raise ValueError(f"{name} transfer without donor")
                    branch = "person" if runs[names[i]] == 1 else "multiple"
                    targets.append((name, i-h, j, key, branch))
    for name, i, j, key, branch in targets:
        witness = "with" if direct[key] - {name} else "without"
        yield branch + "_" + witness, (name, i, j)


def draw(z):
    if len(z.infolist()) != len(z.NameToInfo):
        raise ValueError("Duplicate archive member")
    members = defaultdict(list)
    for m in z.infolist():
        match = re.fullmatch(r"json/enwiki-([0-9]+)-[0-9]+\.json", m.filename)
        if match and (page := int(match[1])) % 5 == 0:
            members[page].append(m)
    frames = defaultdict(lambda: defaultdict(list))
    for page, files in members.items():
        # Read all validation records. Retain the full page only if there is a transfer.
        raw = {m.filename[5:-5]: z.read(m) for m in files}
        if not any(b'"column_repeat"' in b for b in raw.values()):
            continue
        for stratum, coord in page_cells({n: json.loads(b) for n, b in raw.items()}):
            frames[stratum][page].append(coord)
    totals = {s: sum(map(len, g.values())) for s, g in frames.items()}
    checks = json.loads((HERE / "siblings.json").read_bytes())
    valid = json.loads((HERE / "report.json").read_bytes())["refinement"]["validation"]
    strata = {f"{branch}_{w}" for branch in ("person", "multiple") for w in ("with", "without")}
    if (frames.keys() != strata or any(len(frame) < PER_STRATUM for frame in frames.values())
            or len(members) != checks["held_out_pages"]
            or sum(map(len, members.values())) != checks["held_out_tables"]
            or sum(totals.values()) != checks["recipients"]
            or len(set().union(*frames.values())) != checks["recipient_pages"]
            or sum(v for s, v in totals.items() if s.endswith("_with")) != checks["same_header"]["witnessed"]
            or sum(v for s, v in totals.items() if s.startswith("person")) != valid["person_fills"]
            or sum(v for s, v in totals.items() if s.startswith("multiple")) != valid["two_canonical_fills"]):
        raise ValueError("Sampling frame differs from the validation experiments")
    sample, keys, summary = [], [], {}
    for s, frame in sorted(frames.items()):
        selected = sorted(frame, key=lambda p: rank("page", s, p))[:PER_STRATUM]
        summary[s] = dict(cells=totals[s], pages=len(frame), sampled=len(selected))
        for page in selected:
            name, row, col = min(frame[page], key=lambda c: rank("cell", s, c))
            t = json.loads(z.read("json/" + name + ".json"))
            i = len(t["header"]) + row
            code = rank("mask", name, row, col)[:16]
            keys.append(dict(case=code, table=name, row=row, column=col, stratum=s,
                             assigned=t["entity"][i][col], page=page,
                             weight=len(frame)*len(frame[page])/len(selected)))
            sample.append(dict(case=code, page=page, title=t["source"]["title"],
                               caption=t.get("caption"), headings=t["header"],
                               row=t["text"][i], column=col, mention=t["text"][i][col],
                               judgment="", acceptable_ids=[], evidence="", revision="", notes=""))
    if len(set(r["case"] for r in keys)) != len(sample):
        raise ValueError("Case collision")
    summary["unique_sampled_pages"] = len(set(r["page"] for r in keys))
    summary["seed"] = SEED
    summary["cases"] = len(keys)
    summary["sample_digest"] = rank("selection", sorted(r["case"] for r in keys))
    return sample, keys, summary


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    p.add_argument("output", type=Path, help="New local directory")
    args = p.parse_args()
    digest = sha256()
    with args.archive.open("rb") as f:
        for chunk in iter(lambda: f.read(4 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != json.loads((HERE / "report.json").read_bytes())["sha256"]:
        raise ValueError("Different release")
    with ZipFile(args.archive) as z:
        cases, key, summary = draw(z)
    args.output.mkdir()
    summary["archive_sha256"] = digest.hexdigest()
    summary["draw_sha256"] = {}
    for name, rows in (("reviewer-A", cases), ("reviewer-B", cases), ("private-key", key)):
        path = args.output / (name + ".jsonl")
        with path.open("x", encoding="utf-8", newline="\n") as f:
            for r in sorted(rows, key=lambda r: rank(name, r["case"])):
                print(json.dumps(r, ensure_ascii=False), file=f)
        summary["draw_sha256"][path.name] = sha256(path.read_bytes()).hexdigest()
    output = json.dumps(summary, indent=2, sort_keys=True) + "\n"
    (args.output / "sample.json").write_text(output, encoding="ascii")
    print(output)
