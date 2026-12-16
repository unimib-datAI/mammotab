"""Package only the historical Qwen control. See work/regole-corrette/package.py for the corrected release."""
from argparse import ArgumentParser
from hashlib import sha256
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

NAME = "mammotab-2026-v3.0-alpha-reproduction.zip"
RECORDS = ("raw/decisioni.json", "raw/aggiunte.json", "raw/modello.sqlite",
           "results/riesame_253.csv", "results/riscontro_grafo.csv", "results/inferenza.json")


def create(folder):
    kit = folder / "provenienza"
    keep = {f: None for f in ("sorgenti.sha256", "input.sha256", "paper.sha256", "LEGGIMI.md", "prepara.py")}
    for row in (kit / "sorgenti.sha256").read_text().splitlines():
        checksum, name = row.split("  ", 1)
        if name in keep or not name.startswith("sorgenti/") or ".." in Path(name).parts:
            raise ValueError(f"Bad source name {name}")
        keep[name] = checksum
    for name in ("titoli_osservati.csv", "aggiunte.csv"):
        if "sorgenti/work/qualita/compare/" + name not in keep:
            raise ValueError(f"Missing XML lookup dependency {name}")
    dest = folder / NAME
    with ZipFile(dest, "x") as z:
        for name, checksum in sorted(keep.items()):
            data = (kit / name).read_bytes()
            if checksum and sha256(data).hexdigest() != checksum:
                raise ValueError(name)
            z.writestr(ZipInfo("provenienza/" + name), data, compress_type=ZIP_DEFLATED)
        checksums = []
        for path in RECORDS:
            data = (folder.parent / "gguf-finale" / path).read_bytes()
            name = "replay/work/gguf-finale/" + path
            checksums.append(sha256(data).hexdigest() + "  " + name + "\n")
            z.writestr(ZipInfo(name), data, compress_type=ZIP_DEFLATED)
        z.writestr(ZipInfo("replay.sha256"), "".join(checksums).encode("ascii"))
        z.writestr(ZipInfo("README.txt"), (
            "Local code snapshot for the December 2026 incremental generation.\n"
            "Extract under work/rilascio in a new project tree. The 372 files in\n"
            "provenienza/sorgenti include both CSV files needed for XML lookup.\n"
            "Supply the 29 files in input.sha256 relative to the project root and\n"
            "the separate 62-file historical integrity fixture in paper.sha256\n"
            "relative to provenienza. These inputs are outside this source ZIP.\n"
            "Follow provenienza/LEGGIMI.md using the original Python dependencies.\n"
            "For the paper's proposal and ordering experiments, copy replay/work\n"
            "into a freshly prepared tree, preserving the folder structure. Use\n"
            "that tree as ROOT and SNAPSHOT in anc/README.txt. Leave the ledger\n"
            "files out of any new generation run. See replay.sha256 for digests.\n"
            "This private working bundle is separate from the manuscript.\n"
        ).encode("ascii"))
    with ZipFile(dest) as z:
        if z.testzip() or any(z.read("provenienza/" + n) != (kit / n).read_bytes() for n in keep):
            raise ValueError("Source archive mismatch")
    print(sha256(dest.read_bytes()).hexdigest(), dest)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path, help="Local work/rilascio directory")
    create(p.parse_args().folder)
